import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
from langchain_core.messages import AIMessage, HumanMessage
from langchain_core.prompt_values import PromptValue
from langchain_core.runnables import RunnableLambda
from pydantic import BaseModel

from app.main import app
from app.models.validation import DiagramValidationLLMOutput
from app.services.llm import _build_chat_model

DIAGRAM = "Client -> API Gateway -> Order Service -> PostgreSQL"


class FakeChatModel:
    def __init__(self, *, model: str, **_kwargs: object) -> None:
        self.model_name = model

    def with_structured_output(
        self, schema: type[BaseModel]
    ) -> RunnableLambda[PromptValue, BaseModel]:
        def respond(_prompt: PromptValue) -> BaseModel:
            if schema is DiagramValidationLLMOutput:
                return DiagramValidationLLMOutput(
                    is_valid=True,
                    score=100,
                    reasons=[f"Validated by {self.model_name}"],
                    summary="Valid architecture",
                )
            return schema(summary=self.model_name, findings=[])

        return RunnableLambda(respond)

    def invoke(self, _messages: list[HumanMessage]) -> AIMessage:
        return AIMessage(content=f"{DIAGRAM}\nExtracted by {self.model_name}")


class ReviewModelRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        self.client = TestClient(app)
        _build_chat_model.cache_clear()
        self.addCleanup(_build_chat_model.cache_clear)
        self.enabled = self.enterContext(
            patch("app.services.llm.llm_enabled", return_value=True)
        )
        self.models = self.enterContext(
            patch("app.services.llm.ChatOpenAI", side_effect=FakeChatModel)
        )
        self.enterContext(
            patch(
                "app.services.llm.OPENAI_MODELS_BY_DEPTH",
                {"basic": "test-fast", "standard": "test-balanced", "deep": "test-strong"},
            )
        )

    def test_full_review_selects_model_and_preserves_agent_coverage(self) -> None:
        all_agents = {"design", "security", "cost", "availability", "resiliency"}
        cases = (
            ("basic", "test-fast", {"design", "security"}),
            (None, "test-balanced", all_agents),  # Default Standard
            ("deep", "test-strong", all_agents),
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
        self.models.assert_called_once()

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
        self.models.assert_not_called()

    def test_disabled_llm_uses_ocr_and_rules(self) -> None:
        self.enabled.return_value = False
        with patch("app.services.image_parser._parse_with_ocr", return_value=DIAGRAM) as ocr:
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
        self.models.assert_not_called()

    def test_failed_model_setup_preserves_ocr_and_rule_fallbacks(self) -> None:
        self.models.side_effect = ValueError("model setup failed")
        with patch("app.services.image_parser._parse_with_ocr", return_value=DIAGRAM) as ocr:
            response = self.client.post(
                "/api/v1/reviews/full",
                json={
                    "diagram_image_base64": "AA==",
                    "review_depth": "basic",
                    "use_llm_validator": True,
                },
            )
        self.assertEqual(response.status_code, 200, response.text)
        data = response.json()
        self.assertTrue(data["validation"]["is_valid"])
        self.assertTrue(
            any("unavailable" in reason for reason in data["validation"]["reasons"])
        )
        for result in data["agent_results"].values():
            self.assertTrue(result["summary"].startswith("Rule-based"))
        ocr.assert_called_once_with(b"\x00")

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
