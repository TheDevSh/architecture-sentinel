import base64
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
from app.services.llm import _build_chat_model, get_chat_model

# A blank 1x1 image.
TINY_PNG = (
    "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAIAAACQd1PeAA"
    "AADElEQVR4nGP4//8/AAX+Av4N70a4AAAAAElFTkSuQmCC"
)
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
            return schema(
                understanding="A checkout API",
                checks=[],
                findings=[],
                summary=self.model,
            )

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
                USE_LLM_REVIEWS=True,
                OPENAI_API_KEY="test-openai-key",
                ANTHROPIC_API_KEY="test-anthropic-key",
                MODELS={
                    "openai": {
                        "basic": "test-fast",
                        "standard": "test-balanced",
                        "deep": "test-strong",
                    },
                    "anthropic": {
                        "basic": "test-claude-haiku",
                        "standard": "test-claude-sonnet",
                        "deep": "test-claude-opus",
                    },
                },
            )
        )

    def test_full_review_selects_model_and_preserves_agent_coverage(self) -> None:
        all_agents = {"design", "security", "cost", "availability", "resiliency"}
        cases = (
            (None, "basic", "test-fast", {"design", "security"}),
            (None, None, "test-balanced", all_agents),  # Default provider and depth
            ("openai", "deep", "test-strong", all_agents),
            ("anthropic", "basic", "test-claude-haiku", {"design", "security"}),
            ("anthropic", "standard", "test-claude-sonnet", all_agents),
            ("anthropic", "deep", "test-claude-opus", all_agents),
        )
        for provider, depth, model, expected_agents in cases:
            with self.subTest(provider=provider, depth=depth):
                choice = {"provider": provider, "review_depth": depth}
                payload = {k: v for k, v in choice.items() if v}
                response = self.client.post(
                    "/api/v1/reviews/full", json={"diagram_text": DIAGRAM, **payload}
                )
                self.assertEqual(response.status_code, 200, response.text)
                data = response.json()
                self.assertEqual(set(data["agents_run"]), expected_agents)
                self.assertEqual(set(data["agent_results"]), expected_agents)
                self.assertEqual(data["overview"]["model"], model)
                self.assertIn(f"Validated by {model}", data["validation"]["reasons"])
                for result in data["agent_results"].values():
                    self.assertTrue(result["summary"].endswith(f": {model}"))
        self.assertEqual(self.openai.call_count, 3)
        self.assertEqual(self.anthropic.call_count, 3)

    def test_only_providers_with_a_key_are_offered(self) -> None:
        def offered() -> list[str]:
            data = self.client.get("/api/v1/reviews/options").json()
            self.assertNotIn("test-openai-key", str(data))
            return [item["id"] for item in data["providers"]]

        self.assertEqual(offered(), ["openai", "anthropic"])
        with patch.object(config, "ANTHROPIC_API_KEY", " "):
            self.assertEqual(offered(), ["openai"])
        with patch.object(config, "USE_LLM_REVIEWS", False):
            self.assertEqual(offered(), [])

    def test_settings_fit_the_model(self) -> None:
        for name, depth, expected in (
            ("gpt-6.1-terra", "standard", {"reasoning_effort": "medium"}),
            ("gpt-6-luna", "basic", {"reasoning_effort": "low"}),
            ("gpt-4o", "standard", {"temperature": 0}),
        ):
            with (
                self.subTest(name=name),
                patch.dict(config.MODELS["openai"], {depth: name}),
            ):
                get_chat_model("openai", depth)
                settings = dict(self.openai.call_args.kwargs)
                settings.pop("api_key")
                self.assertEqual(settings, {"model": name, **expected})

    def test_single_concern_routes_honor_depth(self) -> None:
        for endpoint, depth, model in (
            ("design", "deep", "test-strong"),
            ("cost", "basic", "test-fast"),
            ("security", "standard", "test-balanced"),
        ):
            with self.subTest(endpoint=endpoint):
                response = self.client.post(
                    f"/api/v1/reviews/{endpoint}",
                    json={
                        "diagram_text": DIAGRAM,
                        "review_depth": depth,
                    },
                )
                self.assertEqual(response.status_code, 200, response.text)
                self.assertEqual(response.json()["agent"], f"{endpoint}-agent")
                self.assertEqual(response.json()["overview"]["model"], model)
                self.assertTrue(response.json()["summary"].endswith(f": {model}"))

    def test_image_uses_selected_model_before_specialist_review(self) -> None:
        response = self.client.post(
            "/api/v1/reviews/full",
            json={
                "diagram_image_base64": TINY_PNG,  # No image is sent to a real provider.
                "review_depth": "basic",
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
                    "provider": "anthropic",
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
            if "format" not in payload["output_config"]:
                content = [
                    {"type": "thinking", "thinking": "Thinking", "signature": "test"},
                    {"type": "text", "text": DIAGRAM},
                ]
            else:
                schema = payload["output_config"]["format"]["schema"]
                result = (
                    {"is_valid": True, "score": 100, "reasons": [], "summary": "Valid"}
                    if "is_valid" in schema["properties"]
                    else {
                        "understanding": "A checkout API",
                        "checks": [],
                        "findings": [],
                        "summary": "Claude review",
                    }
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
            with patch.dict(config.MODELS["anthropic"], {"deep": "claude-opus-5-6"}):
                response = self.client.post(
                    "/api/v1/reviews/design",
                    json={
                        "diagram_image_base64": TINY_PNG,
                        "review_depth": "deep",
                        "provider": "anthropic",
                    },
                )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["summary"].endswith(": Claude review"))
        vision, validation, review = payloads
        for payload in payloads:
            self.assertEqual(payload["model"], "claude-opus-5-6")
            self.assertNotIn("temperature", payload)
            self.assertEqual(payload["output_config"]["effort"], "medium")
        self.assertIn(
            {
                "type": "image",
                "source": {"type": "base64", "media_type": "image/png", "data": TINY_PNG},
            },
            vision["messages"][0]["content"],
        )
        for payload in (validation, review):
            self.assertEqual(payload["output_config"]["format"]["type"], "json_schema")
            self.assertNotIn("tool_choice", payload)
        self.openai.assert_not_called()

    def test_provider_without_a_key_is_an_error_not_a_switch(self) -> None:
        for provider, key in (
            ("openai", "OPENAI_API_KEY"),
            ("anthropic", "ANTHROPIC_API_KEY"),
        ):
            with self.subTest(provider=provider), patch.object(config, key, ""):
                response = self.client.post(
                    "/api/v1/reviews/full",
                    json={"diagram_text": DIAGRAM, "provider": provider},
                )
                self.assertEqual(response.status_code, 503)
                self.assertIn("API key is set", response.json()["detail"])
        self.openai.assert_not_called()
        self.anthropic.assert_not_called()

    def test_default_provider_is_one_with_a_key(self) -> None:
        with patch.object(config, "OPENAI_API_KEY", ""):
            response = self.client.post(
                "/api/v1/reviews/design", json={"diagram_text": DIAGRAM}
            )
        self.assertEqual(response.json()["overview"]["model"], "test-claude-sonnet")

    def test_invalid_input_never_selects_a_model(self) -> None:
        response = self.client.post(
            "/api/v1/reviews/full",
            json={
                "diagram_text": "An unrelated sentence.",
                "diagram_image_base64": TINY_PNG,
                "review_depth": "deep",
                "provider": "anthropic",
            },
        )
        self.assertEqual(response.status_code, 422)
        self.openai.assert_not_called()
        self.anthropic.assert_not_called()

    def test_disabled_llm_uses_ocr_and_rules(self) -> None:
        with (
            patch.object(config, "USE_LLM_REVIEWS", False),
            patch("app.services.image_parser._parse_with_ocr", return_value=DIAGRAM) as ocr,
        ):
            response = self.client.post(
                "/api/v1/reviews/design",
                json={
                    "diagram_image_base64": TINY_PNG,
                    "review_depth": "deep",
                    "provider": "anthropic",
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        self.assertTrue(response.json()["summary"].startswith("Rule-based"))
        ocr.assert_called_once_with(base64.b64decode(TINY_PNG))
        self.openai.assert_not_called()
        self.anthropic.assert_not_called()

    def test_failed_architecture_check_is_an_error_not_a_rule_decision(self) -> None:
        self.openai.side_effect = ValueError("model setup failed")
        with (
            patch("app.validators.pipeline.RuleBasedDiagramValidator.validate") as rules,
        ):
            response = self.client.post(
                "/api/v1/reviews/full",
                json={"diagram_text": DIAGRAM, "review_depth": "basic"},
            )
        self.assertEqual(response.status_code, 503, response.text)
        self.assertIn("test-fast failed", response.json()["detail"])
        rules.assert_not_called()

    def test_failed_image_reading_is_an_error_and_ocr_never_runs(self) -> None:
        image = {"diagram_image_base64": TINY_PNG, "review_depth": "basic"}
        requests = (
            ("read-image", image),
            ("full", image),
            ("security", image),
            ("full", {**image, "diagram_text": DIAGRAM}),
        )
        failures = {
            "call fails": {"side_effect": ValueError("secret provider detail")},
            "empty answer": {"return_value": AIMessage(content=" ")},
        }
        for name, failure in failures.items():
            with (
                patch.object(FakeChatModel, "invoke", **failure),
                patch.object(FakeChatModel, "with_structured_output") as later_calls,
                patch("app.services.image_parser._parse_with_ocr") as ocr,
            ):
                for route, payload in requests:
                    with self.subTest(failure=name, route=route, payload=list(payload)):
                        response = self.client.post(f"/api/v1/reviews/{route}", json=payload)
                        self.assertEqual(response.status_code, 503, response.text)
                        detail = response.json()["detail"]
                        self.assertIn("could not read this image", detail)
                        self.assertIn("test-fast failed", detail)
                        self.assertNotIn("secret", detail)
                ocr.assert_not_called()
                later_calls.assert_not_called()

    def test_image_reading_without_a_key_is_an_error(self) -> None:
        with (
            patch.object(config, "ANTHROPIC_API_KEY", ""),
            patch("app.services.image_parser._parse_with_ocr") as ocr,
        ):
            response = self.client.post(
                "/api/v1/reviews/read-image",
                json={"diagram_image_base64": TINY_PNG, "provider": "anthropic"},
            )
        self.assertEqual(response.status_code, 503)
        self.assertIn("no Claude API key is set", response.json()["detail"])
        ocr.assert_not_called()

    def test_failed_specialist_is_not_assessed_and_rules_never_run(self) -> None:
        original = FakeChatModel.with_structured_output

        def structured(model, schema, **kwargs):
            if schema.__name__.startswith(self.failing):
                return RunnableLambda(lambda _: 1 / 0)
            return original(model, schema, **kwargs)

        text = "Client -> API -> Database. There is no authentication."
        with (
            patch.object(FakeChatModel, "with_structured_output", structured),
            patch("app.agents.keyword_rules.KeywordRule.failed") as rules,
        ):
            self.failing = ("SecurityReview",)
            some = self.client.post("/api/v1/reviews/full", json={"diagram_text": text})
            self.failing = ("Security", "Design", "Cost", "Avail", "Resil")
            none = self.client.post("/api/v1/reviews/full", json={"diagram_text": text})
        rules.assert_not_called()

        self.assertEqual(some.status_code, 200, some.text)
        security = some.json()["agent_results"]["security"]
        self.assertIsNone(security["score"])
        self.assertIn("call to test-balanced failed", security["summary"])
        self.assertEqual(some.json()["overview"]["review_method"], "llm")
        self.assertEqual(some.json()["overview"]["not_assessed"], ["security"])
        self.assertEqual(some.json()["overall_score"], 100)

        self.assertIsNone(none.json()["overall_score"])
        self.assertEqual(none.json()["overview"]["review_method"], "none")
        self.assertIn("Nothing was assessed", none.json()["overview"]["conclusion"])

    def test_ai_decides_without_the_word_list(self) -> None:
        with patch("app.validators.pipeline.RuleBasedDiagramValidator.validate") as rules:
            response = self.client.post(
                "/api/v1/reviews/design", json={"diagram_text": "Orion -> Zephyrix"}
            )
        self.assertEqual(response.status_code, 200, response.text)
        rules.assert_not_called()

    def test_semantic_rejection_still_blocks_specialists(self) -> None:
        rejection = DiagramValidationLLMOutput(
            is_valid=False, score=10, reasons=["Not high-level"], summary="Rejected"
        )
        with patch.object(
            FakeChatModel, "with_structured_output", return_value=RunnableLambda(lambda _: rejection)
        ) as structured:
            response = self.client.post(
                "/api/v1/reviews/design",
                json={"diagram_text": DIAGRAM},
            )
        self.assertEqual(response.status_code, 422)
        structured.assert_called_once_with(DiagramValidationLLMOutput)
