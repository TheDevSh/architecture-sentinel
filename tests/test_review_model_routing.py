import json
import unittest
from unittest.mock import patch

import httpx2
from fastapi.testclient import TestClient
from langchain_anthropic import ChatAnthropic
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.prompt_values import PromptValue
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel

from app import config
from app.main import app
from app.models.validation import DiagramValidationLLMOutput
from app.services.llm import _build_chat_model

DIAGRAM = "Client -> API Gateway -> Order Service -> PostgreSQL"


class FakeChatModel:
    def __init__(self, *, model: str, **_kwargs: object) -> None:
        self.model = model

    def with_structured_output(
        self, schema: type[BaseModel], *, method: str | None = None
    ) -> RunnableLambda[PromptValue, BaseModel]:
        if self.model.startswith("test-claude-") and method != "json_schema":
            raise AssertionError("Claude reviews must use native structured output")

        def respond(_prompt: PromptValue) -> BaseModel:
            if schema is DiagramValidationLLMOutput:
                return DiagramValidationLLMOutput(
                    is_valid=True,
                    score=100,
                    reasons=[f"Validated by {self.model}"],
                    summary="Valid architecture",
                )
            return schema(summary=self.model, findings=[])

        return RunnableLambda(respond)

    def invoke(self, _messages: list[HumanMessage]) -> AIMessage:
        return AIMessage(content=f"{DIAGRAM}\nExtracted by {self.model}")


class ReviewModelRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        _build_chat_model.cache_clear()
        self.addCleanup(_build_chat_model.cache_clear)
        self.openai = self.enterContext(
            patch("app.services.llm.ChatOpenAI", side_effect=FakeChatModel)
        )
        self.anthropic = self.enterContext(
            patch("app.services.llm.ChatAnthropic", side_effect=FakeChatModel)
        )
        self.enterContext(
            patch.multiple(
                config,
                USE_LLM_REIVEWS=True,
                OPENAI_API_KEY="test-openai-key",
                ANTHROPIC_API_KEY="test-anthropic-key",
                OPENAI_MODELS_BY_DEPTH={"basic": "test-fast", "standard": "test-balanced"},
                ANTHROPIC_MODEL_DEEP="test-claude-opus",
            )
        )

    def test_full_review_selects_model_and_preserves_agent_coverage(self) -> None:
        all_agents = {"design", "security", "cost", "availability", "resiliency"}
        cases = (
            ("basic", "test-fast", {"design", "security"}),
            (None, "test-balanced", all_agents),  # Default Standard
            ("deep", "test-claude-opus", all_agents),
        )
        for depth, model, expected_agents in cases:
            with self.subTest(depth=depth):
                payload = {"diagram_text": DIAGRAM, "use_llm_validator": True}
                if depth is not None:
                    payload["review_depth"] = depth
                response = self.client.post("/api/v1/reviews/full", json=payload)
                self.assertEqual(response.status_code, 200, response.text)
                data = response.json()
                self.assertEqual(set(data["agents_run"]), expected_agents)
                self.assertEqual(set(data["agent_results"]), expected_agents)
                self.assertIn(f"Validated by {model}", data["validation"]["reasons"])
                for result in data["agent_results"].values():
                    self.assertTrue(result["summary"].endswith(f": {model}"))
        self.assertEqual(self.openai.call_count, 2)
        self.anthropic.assert_called_once()

    def test_single_concern_routes_honor_depth(self) -> None:
        for endpoint, depth, model in (
            ("design", "deep", "test-claude-opus"),
            ("cost", "basic", "test-fast"),
            ("security", "standard", "test-balanced"),
        ):
            with self.subTest(endpoint=endpoint):
                response = self.client.post(
                    f"/api/v1/reviews/{endpoint}",
                    json={
                        "diagram_text": DIAGRAM,
                        "review_depth": depth,
                        "use_llm_validator": False,
                    },
                )
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["agent"], f"{endpoint}-agent")
                self.assertTrue(response.json()["summary"].endswith(f": {model}"))

    def test_image_uses_selected_model_before_specialist_review(self) -> None:
        response = self.client.post(
            "/api/v1/reviews/full",
            json={
                "diagram_image_base64": "AA==",  # No image is sent to a real provider.
                "review_depth": "basic",
                "use_llm_validator": False,
            },
        )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["image_parsed"])
        self.assertIn(
            "Extracted by test-fast", response.json()["validation"]["diagram_text"]
        )
        self.openai.assert_called_once()
        self.anthropic.assert_not_called()

    def test_deep_works_without_openai_key(self) -> None:
        with patch.object(config, "OPENAI_API_KEY", ""):
            response = self.client.post(
                "/api/v1/reviews/design",
                json={
                    "diagram_text": DIAGRAM,
                    "review_depth": "deep",
                    "use_llm_validator": True,
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["summary"].endswith(": test-claude-opus"))
        self.anthropic.assert_called_once()
        self.openai.assert_not_called()

    def test_native_claude_payloads_and_responses(self) -> None:
        payloads: list[dict] = []

        def respond(request: httpx2.Request) -> httpx2.Response:
            self.assertEqual(request.url.path, "/v1/messages")
            payload = json.loads(request.content)
            payloads.append(payload)
            if "output_config" not in payload:
                content = [
                    {"type": "thinking", "thinking": "Thinking", "signature": "test"},
                    {"type": "text", "text": DIAGRAM},
                ]
            else:
                schema = payload["output_config"]["format"]["schema"]
                result = (
                    {"is_valid": True, "score": 100, "reasons": [], "summary": "Valid"}
                    if "is_valid" in schema["properties"]
                    else {"summary": "Claude review", "findings": []}
                )
                content = [{"type": "text", "text": json.dumps(result)}]
            return httpx2.Response(
                200,
                json={
                    "id": "msg_test",
                    "type": "message",
                    "role": "assistant",
                    "model": payload["model"],
                    "content": content,
                    "stop_reason": "end_turn",
                    "stop_sequence": None,
                    "usage": {"input_tokens": 10, "output_tokens": 10},
                },
            )

        with httpx2.Client(transport=httpx2.MockTransport(respond)) as http_client:
            self.anthropic.side_effect = lambda **kwargs: ChatAnthropic(
                **kwargs, http_client=http_client, base_url="https://api.anthropic.com"
            )
            with patch.object(config, "ANTHROPIC_MODEL_DEEP", "claude-opus-5-6"):
                response = self.client.post(
                    "/api/v1/reviews/design",
                    json={
                        "diagram_image_base64": "AA==",
                        "review_depth": "deep",
                        "use_llm_validator": True,
                    },
                )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["summary"].endswith(": Claude review"))
        vision, validation, review = payloads
        for payload in payloads:
            self.assertEqual(payload["model"], "claude-opus-5-6")
            self.assertNotIn("temperature", payload)
        self.assertIn(
            {
                "type": "image",
                "source": {"type": "base64", "media_type": "image/png", "data": "AA=="},
            },
            vision["messages"][0]["content"],
        )
        for payload in (validation, review):
            self.assertEqual(payload["output_config"]["format"]["type"], "json_schema")
            self.assertNotIn("tool_choice", payload)
        self.openai.assert_not_called()

    def test_anthropic_key_does_not_enable_openai_reviews(self) -> None:
        with patch.object(config, "OPENAI_API_KEY", ""):
            for depth in ("basic", "standard"):
                with self.subTest(depth=depth):
                    response = self.client.post(
                        "/api/v1/reviews/design",
                        json={"diagram_text": DIAGRAM, "review_depth": depth},
                    )
                    self.assertEqual(response.status_code, 200, response.text)
                    self.assertTrue(response.json()["summary"].startswith("Rule-based"))
        self.openai.assert_not_called()
        self.anthropic.assert_not_called()

    def test_missing_anthropic_key_does_not_route_deep_to_openai(self) -> None:
        with (
            patch.object(config, "ANTHROPIC_API_KEY", ""),
            patch("app.services.image_parser._parse_with_ocr", return_value=DIAGRAM) as ocr,
        ):
            response = self.client.post(
                "/api/v1/reviews/full",
                json={
                    "diagram_image_base64": "AA==",
                    "review_depth": "deep",
                    "use_llm_validator": True,
                },
            )
        self.assert_rule_based_full_response(response)
        ocr.assert_called_once_with(b"\x00")
        self.openai.assert_not_called()
        self.anthropic.assert_not_called()

    def test_invalid_input_never_selects_a_model(self) -> None:
        response = self.client.post(
            "/api/v1/reviews/full",
            json={
                "diagram_text": "An unrelated sentence.",
                "diagram_image_base64": "AA==",
                "review_depth": "deep",
                "use_llm_validator": True,
            },
        )
        self.assertEqual(response.status_code, 422)
        self.openai.assert_not_called()
        self.anthropic.assert_not_called()

    def test_disabled_llm_uses_ocr_and_rules(self) -> None:
        with (
            patch.object(config, "USE_LLM_REIVEWS", False),
            patch("app.services.image_parser._parse_with_ocr", return_value=DIAGRAM) as ocr,
        ):
            response = self.client.post(
                "/api/v1/reviews/design",
                json={
                    "diagram_image_base64": "AA==",
                    "review_depth": "deep",
                    "use_llm_validator": True,
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["summary"].startswith("Rule-based"))
        ocr.assert_called_once_with(b"\x00")
        self.openai.assert_not_called()
        self.anthropic.assert_not_called()

    def test_failed_model_setup_preserves_ocr_and_rule_fallbacks(self) -> None:
        self.openai.side_effect = ValueError("model setup failed")
        with patch("app.services.image_parser._parse_with_ocr", return_value=DIAGRAM) as ocr:
            response = self.client.post(
                "/api/v1/reviews/full",
                json={
                    "diagram_image_base64": "AA==",
                    "review_depth": "basic",
                    "use_llm_validator": True,
                },
            )
        self.assert_rule_based_full_response(response)
        ocr.assert_called_once_with(b"\x00")

    def test_claude_invocation_failure_preserves_fallbacks(self) -> None:
        error = RuntimeError("Claude unavailable")

        def fail(_prompt: PromptValue) -> BaseModel:
            raise RuntimeError("Claude unavailable")

        with (
            patch.object(FakeChatModel, "invoke", side_effect=error),
            patch.object(
                FakeChatModel,
                "with_structured_output",
                return_value=RunnableLambda(fail),
            ),
            patch("app.services.image_parser._parse_with_ocr", return_value=DIAGRAM) as ocr,
        ):
            response = self.client.post(
                "/api/v1/reviews/full",
                json={
                    "diagram_image_base64": "AA==",
                    "review_depth": "deep",
                    "use_llm_validator": True,
                },
            )
        self.assert_rule_based_full_response(response)
        ocr.assert_called_once_with(b"\x00")
        self.openai.assert_not_called()
        self.anthropic.assert_called_once()

    def assert_rule_based_full_response(self, response: httpx2.Response) -> None:
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertTrue(data["validation"]["is_valid"])
        self.assertTrue(
            any("unavailable" in reason for reason in data["validation"]["reasons"])
        )
        for result in data["agent_results"].values():
            self.assertTrue(result["summary"].startswith("Rule-based"))

    def test_semantic_rejection_still_blocks_specialists(self) -> None:
        rejection = DiagramValidationLLMOutput(
            is_valid=False, score=10, reasons=["Not high-level"], summary="Rejected"
        )
        with patch.object(
            FakeChatModel, "with_structured_output", return_value=RunnableLambda(lambda _: rejection)
        ) as structured:
            response = self.client.post(
                "/api/v1/reviews/design",
                json={"diagram_text": DIAGRAM, "use_llm_validator": True},
            )
        self.assertEqual(response.status_code, 422)
        structured.assert_called_once_with(DiagramValidationLLMOutput)
