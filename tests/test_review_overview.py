import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import config
from app.agents.overview import full_overview
from app.agents.security_agent import SecurityAgent
from app.main import app
from app.models.design_review import (
    DesignFinding,
    DesignReviewRequest,
    ReviewCheck,
)
from app.models.security_review import SecurityReviewLLMOutput
from app.services.diagram_facts import Connection, read_diagram_facts

DIAGRAM = "Client -> API Gateway -> Order Service -> PostgreSQL"
CONTEXT = (
    "Public checkout API. There is no authentication and no timeout. Every call is "
    "synchronous. PostgreSQL is a single instance."
)
COMPONENTS = ["Client", "API Gateway", "Order Service", "PostgreSQL"]


class DiagramFactsTests(unittest.TestCase):
    def test_reads_components_from_each_format(self) -> None:
        cases = {
            "arrow": DIAGRAM,
            "arrow_with_prose": f"{DIAGRAM}. It is a public API.",
            "mermaid": (
                "flowchart LR\n  Client -->|HTTPS| GW[API Gateway]\n"
                "  GW -- calls --> OS(Order Service)\n  OS -.-> DB[(PostgreSQL)]"
            ),
            "mermaid_c4": (
                'C4Container\n  Person(c, "Client")\n  Container(g, "API Gateway")\n'
                '  Container(o, "Order Service")\n  ContainerDb(d, "PostgreSQL")\n'
                '  Rel(c, g, "calls")\n  Rel(g, o, "calls")\n  Rel(o, d, "reads")'
            ),
            "plantuml": (
                '@startuml\n[Client] --> [API Gateway] : HTTPS\n[Order Service] as OS\n'
                'database "PostgreSQL" as db\n[API Gateway] -down-> OS\nOS --> db\n@enduml'
            ),
            "graphviz": (
                'digraph G { Client -> gw; gw [label="API Gateway"]; '
                'gw -> "Order Service" [label="calls"]; "Order Service" -> PostgreSQL; }'
            ),
        }
        for name, text in cases.items():
            with self.subTest(name=name):
                facts = read_diagram_facts(text)
                self.assertEqual(facts.components, COMPONENTS)
                self.assertEqual(facts.connection_count, 3)

    def test_reads_arrow_direction(self) -> None:
        facts = read_diagram_facts("@startuml\n[A] <-- [B]\n[B] <--> [C]\n@enduml")
        self.assertEqual(
            facts.connections, [Connection("B", "A"), Connection("B", "C", two_way=True)]
        )

    def test_mermaid_groups_are_listed_by_title(self) -> None:
        facts = read_diagram_facts(
            'flowchart LR\n  subgraph Lake["Data Lake"]\n    S3[(Raw Files)]\n  end\n'
            "  subgraph Net[Private Network]\n    App[Service]\n  end\n"
            "  App --> Lake\n  Client --> Net"
        )
        self.assertEqual(
            facts.components,
            ["Service", "Data Lake", "Client", "Private Network", "Raw Files"],
        )

    def test_unstructured_text_yields_no_components(self) -> None:
        self.assertEqual(read_diagram_facts("API Gateway Order Service").components, [])


class RuleOverviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.enterContext(patch.object(config, "USE_LLM_REVIEWS", False))
        self.client = TestClient(app)

    def post(self, review: str) -> dict:
        response = self.client.post(
            f"/api/v1/reviews/{review}",
            json={"diagram_text": DIAGRAM, "context": CONTEXT},
        )
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    def test_every_route_explains_the_review(self) -> None:
        for review in ("design", "security", "full"):
            with self.subTest(review=review):
                overview = self.post(review)["overview"]
                self.assertEqual(overview["review_method"], "rules")
                self.assertIsNone(overview["model"])
                self.assertIn("4 components and 3 connections", overview["understanding"])
                self.assertIn("Public checkout API.", overview["understanding"])
                self.assertIn("arrow notation", overview["approach"][0])
                self.assertTrue(overview["checks"])
                self.assertIn("Start with:", overview["conclusion"])

    def test_full_review_lists_checks_from_every_specialist(self) -> None:
        data = self.post("full")
        specialists = {check["specialist"] for check in data["overview"]["checks"]}
        self.assertEqual(specialists, set(data["agents_run"]))

    def test_cost_without_ai_is_not_assessed_or_scored(self) -> None:
        cost = self.post("cost")
        self.assertIsNone(cost["score"])
        self.assertEqual(cost["findings"], [])
        self.assertEqual(cost["overview"]["review_method"], "none")
        self.assertIn("AI review is turned off", cost["overview"]["conclusion"])

        full = self.post("full")
        scores = [r["score"] for r in full["agent_results"].values()]
        scored = [score for score in scores if score is not None]
        self.assertEqual(len(scored), 4)
        # The average leaves cost out. The High finding then limits it to 75.
        self.assertGreater(sum(scored) / 4, 75)
        self.assertEqual(full["overall_score"], 75)
        self.assertIn("Ran 4 specialists", " ".join(full["overview"]["approach"]))
        self.assertIn("Cost risks were not assessed", " ".join(full["overview"]["approach"]))

    def test_rule_that_does_not_apply_is_not_reported_as_passed(self) -> None:
        checks = {c["area"]: c["result"] for c in self.post("design")["overview"]["checks"]}
        self.assertEqual(checks["Asynchronous processing"], "issue_found")
        checks = {
            c["area"]: c["result"] for c in self.post("security")["overview"]["checks"]
        }
        self.assertEqual(checks["Encryption"], "not_assessed")


class LLMOverviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self.request = DesignReviewRequest(diagram_text=DIAGRAM)
        self.enterContext(
            patch.multiple(
                config,
                USE_LLM_REVIEWS=True,
                OPENAI_API_KEY="test",
                MODELS={"openai": {"standard": "test-model"}},
            )
        )
        self.output = SecurityReviewLLMOutput(
            understanding="A checkout API.",
            checks=[
                ReviewCheck(area="Sign-in", looked_for="OAuth.", result="issue_found")
            ],
            findings=[
                DesignFinding(
                    severity="HIGH",
                    category="Security",
                    issue="No sign-in is shown.",
                    impact="Anyone can call it.",
                    recommendation="Add OAuth.",
                )
            ],
            summary="Sign-in matters most.",
        )

    def test_uses_the_model_explanation(self) -> None:
        with patch(
            "app.agents.security_agent.invoke_diagram_prompt", return_value=self.output
        ):
            overview = SecurityAgent().review(self.request).overview
        assert overview is not None
        self.assertEqual(overview.review_method, "llm")
        self.assertEqual(overview.understanding, "A checkout API.")
        self.assertEqual(overview.checks[0].specialist, "security")
        self.assertEqual(overview.conclusion, "Sign-in matters most.")

    def test_failed_model_call_is_disclosed(self) -> None:
        with patch(
            "app.agents.security_agent.invoke_diagram_prompt", side_effect=RuntimeError
        ):
            fallback = SecurityAgent().review(self.request)
        assert fallback.overview is not None
        self.assertIn("call to test-model failed", fallback.overview.approach[0])

        with patch(
            "app.agents.security_agent.invoke_diagram_prompt", return_value=self.output
        ):
            reviewed = SecurityAgent().review(self.request)
        mixed = full_overview(
            self.request, {"design": fallback, "security": reviewed}, [], []
        )
        self.assertIsNone(fallback.overview.model)
        self.assertEqual(mixed.review_method, "llm")
        self.assertEqual(mixed.not_assessed, ["design"])
        self.assertEqual(mixed.model, "test-model")
        self.assertEqual(mixed.understanding, "A checkout API.")


if __name__ == "__main__":
    unittest.main()
