import re
import unittest
from typing import get_args
from unittest.mock import patch

from fastapi.testclient import TestClient

from app import config
from app.main import app
from app.models.design_review import DesignFinding
from app.models.standards import StandardCategory
from app.services.standards import (
    cited_standards,
    keep_known_standards,
    load_standards,
)
from tests.test_prompts import PROMPTS

CATEGORIES = get_args(StandardCategory)
SOURCE_URLS = {
    "AWS": "https://docs.aws.amazon.com/wellarchitected/",
    "Azure": "https://learn.microsoft.com/en-us/azure/well-architected/",
    "Google Cloud": "https://docs.cloud.google.com/architecture/framework/",
}


def finding(*standards: str) -> DesignFinding:
    return DesignFinding(
        severity="LOW",
        category="x",
        issue="x",
        impact="x",
        recommendation="x",
        standards=list(standards),
    )


class StandardsTests(unittest.TestCase):
    def test_catalogue_is_consistent(self) -> None:
        items = [item for category in CATEGORIES for item in load_standards(category)]
        self.assertEqual(len(items), len({item.id for item in items}))
        for item in items:
            with self.subTest(id=item.id):
                self.assertRegex(item.id, r"^(DES|SEC|COST|AVL|RES)-\d\d$")
                for source in item.sources:
                    self.assertTrue(source.url.startswith(SOURCE_URLS[source.framework]))

    def test_each_prompt_lists_exactly_its_own_standards(self) -> None:
        for category in CATEGORIES:
            with self.subTest(category=category):
                system, _ = PROMPTS[category].format_messages(diagram_text="", context="")
                self.assertEqual(
                    set(re.findall(r"^- ([A-Z]+-\d\d) ", system.text, re.MULTILINE)),
                    {item.id for item in load_standards(category)},
                )

    def test_invented_and_borrowed_ids_are_dropped(self) -> None:
        kept = keep_known_standards(
            "security", [finding("SEC-01", "SEC-99", "COST-01", "SEC-01")]
        )
        self.assertEqual(kept[0].standards, ["SEC-01"])
        self.assertEqual([item.id for item in cited_standards(kept)], ["SEC-01"])

    def test_rule_findings_cite_standards_the_response_explains(self) -> None:
        with patch.object(config, "USE_LLM_REVIEWS", False):
            data = TestClient(app).post(
                "/api/v1/reviews/full",
                json={"diagram_text": "Client -> API Gateway -> Order Database"},
            ).json()
        cited = {s for item in data["findings"] for s in item["standards"]}
        self.assertTrue(all(item["standards"] for item in data["findings"]))
        self.assertEqual(cited, {item["id"] for item in data["overview"]["standards"]})


if __name__ == "__main__":
    unittest.main()
