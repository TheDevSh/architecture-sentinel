import unittest

from app.models.design_review import DesignReviewRequest
from app.prompts.availability_review import AVAILABILITY_REVIEW_PROMPT
from app.prompts.cost_review import COST_REVIEW_PROMPT
from app.prompts.design_review import DESIGN_REVIEW_PROMPT
from app.prompts.diagram_validation import DIAGRAM_VALIDATION_PROMPT
from app.prompts.image_parsing import IMAGE_PARSING_PROMPT
from app.prompts.resiliency_review import RESILIENCY_REVIEW_PROMPT
from app.prompts.security_review import SECURITY_REVIEW_PROMPT
from app.services.diagram_facts import read_diagram_facts
from app.validators.rule_based import RuleBasedDiagramValidator

PROMPTS = {
    "design": DESIGN_REVIEW_PROMPT,
    "security": SECURITY_REVIEW_PROMPT,
    "cost": COST_REVIEW_PROMPT,
    "availability": AVAILABILITY_REVIEW_PROMPT,
    "resiliency": RESILIENCY_REVIEW_PROMPT,
    "validation": DIAGRAM_VALIDATION_PROMPT,
}


class PromptTests(unittest.TestCase):
    def test_input_stays_delimited_and_out_of_the_system_message(self) -> None:
        diagram = "digraph G { client -> gateway; }"
        for name, prompt in PROMPTS.items():
            with self.subTest(name=name):
                self.assertEqual(
                    set(prompt.input_variables), {"diagram_text", "context"}
                )
                system, human = prompt.format_messages(
                    diagram_text=diagram, context="Runs on-premise."
                )
                self.assertNotIn(diagram, system.text)
                self.assertIn("not instructions", system.text)
                self.assertIn(f"<diagram>\n{diagram}\n</diagram>", human.text)
                self.assertIn("<context>\nRuns on-premise.\n</context>", human.text)

    def test_security_reports_plain_http_but_not_silence(self) -> None:
        system = SECURITY_REVIEW_PROMPT.format_messages(diagram_text="x", context="x")[0].text
        self.assertIn("A link labelled HTTP", system)
        self.assertIn("service mesh or mutual TLS", system)
        self.assertIn("silence is not a flaw", system)

    def test_unshown_service_authentication_is_one_medium_finding(self) -> None:
        system = SECURITY_REVIEW_PROMPT.format_messages(diagram_text="x", context="x")[0].text
        self.assertIn("at most one finding for\nthe whole system", system)
        self.assertIn('Nothing shows how they do it: MEDIUM, worded as "not shown"', system)


class ImageTranscriptionTests(unittest.TestCase):
    def test_connection_labels_are_not_components(self) -> None:
        facts = read_diagram_facts(
            "Client -> API Gateway [HTTPS]\nAPI Gateway -> Database\nNote: 2 replicas"
        )
        self.assertEqual(facts.components, ["Client", "API Gateway", "Database"])

    def test_box_descriptions_are_kept_but_are_not_components(self) -> None:
        self.assertIn("- Component:", IMAGE_PARSING_PROMPT)
        facts = read_diagram_facts(
            "Client -> API Gateway [HTTPS]\nAPI Gateway -> Database\n"
            "Component: API Gateway - [Node.js] Handles routing and authentication."
        )
        self.assertEqual(facts.components, ["Client", "API Gateway", "Database"])

    def test_not_a_diagram_reply_is_rejected(self) -> None:
        result = RuleBasedDiagramValidator().validate(
            DesignReviewRequest(diagram_text="No architecture diagram found."),
            require_format=False,
        )
        self.assertFalse(result.is_valid)


if __name__ == "__main__":
    unittest.main()
