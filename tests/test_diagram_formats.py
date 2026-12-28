import unittest

from app.models.design_review import DesignReviewRequest
from app.validators.formats import check_diagram_format
from app.validators.pipeline import DiagramValidationPipeline
from app.validators.rule_based import RuleBasedDiagramValidator


ARROW = "Client -> API Gateway -> Order Service -> PostgreSQL"
MERMAID = """flowchart LR
  Client --> APIGateway[API Gateway]
  APIGateway --> OrderService[Order Service]
  OrderService --> PostgreSQL
"""
PLANTUML = """@startuml
[Client] --> [API Gateway]
[API Gateway] --> [Order Service]
[Order Service] --> [PostgreSQL]
@enduml
"""
GRAPHVIZ = """digraph G {
  Client -> Gateway;
  Gateway -> OrderService;
  OrderService -> PostgreSQL;
}
"""


class DiagramFormatTests(unittest.TestCase):
    def test_accepts_supported_formats(self) -> None:
        cases = {
            "arrow": ARROW,
            "mermaid": MERMAID,
            "plantuml": PLANTUML,
            "graphviz": GRAPHVIZ,
            "fenced_mermaid": f"```mermaid\n{MERMAID}```",
        }
        for expected, text in cases.items():
            with self.subTest(expected=expected):
                result = check_diagram_format(text)
                self.assertTrue(result.is_valid, result.reasons)
                self.assertEqual(
                    result.detected_format,
                    "mermaid" if expected == "fenced_mermaid" else expected,
                )

    def test_rejects_prose_code_and_unsupported_mermaid(self) -> None:
        rejected = [
            "The capital of France is Paris and the event is tonight",
            "This eventually streams messages downstream to workers",
            'def hello(): print("world")',
            "sequenceDiagram\n  Client->>API: call",
            "pie title Pets\n  \"Dogs\": 1",
        ]
        for text in rejected:
            with self.subTest(text=text):
                result = check_diagram_format(text)
                self.assertFalse(result.is_valid, result.reasons)


class RuleBasedFormatGateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.validator = RuleBasedDiagramValidator()
        self.pipeline = DiagramValidationPipeline()

    def test_arrow_and_mermaid_pass_architecture_checks(self) -> None:
        for text in (ARROW, MERMAID, PLANTUML, GRAPHVIZ):
            with self.subTest(text=text.splitlines()[0]):
                result = self.validator.validate(
                    DesignReviewRequest(diagram_text=text)
                )
                self.assertTrue(result.is_valid, result.reasons)
                self.assertIn(
                    result.detected_format,
                    {"arrow", "mermaid", "plantuml", "graphviz"},
                )

    def test_prose_is_rejected_before_keyword_scoring(self) -> None:
        result = self.validator.validate(
            DesignReviewRequest(
                diagram_text="This eventually streams messages downstream to workers"
            )
        )
        self.assertFalse(result.is_valid)
        self.assertEqual(result.score, 0)
        self.assertIsNone(result.detected_format)

    def test_pipeline_rejects_unsupported_text(self) -> None:
        prepared = self.pipeline.prepare(
            DesignReviewRequest(
                diagram_text="The capital of France is Paris and the event is tonight"
            )
        )
        self.assertFalse(prepared.validation.is_valid)
        self.assertEqual(prepared.validation.score, 0)

    def test_pipeline_accepts_existing_arrow_example(self) -> None:
        prepared = self.pipeline.prepare(
            DesignReviewRequest(diagram_text=ARROW, use_llm_validator=False)
        )
        self.assertTrue(prepared.validation.is_valid, prepared.validation.reasons)
        self.assertEqual(prepared.validation.detected_format, "arrow")


if __name__ == "__main__":
    unittest.main()
