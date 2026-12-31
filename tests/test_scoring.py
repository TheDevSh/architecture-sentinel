import re
import unittest
from pathlib import Path

from app.agents.orchestrator import _aggregate_results
from app.agents.scoring import SCORE_LIMITS, SEVERITY_POINTS, score_from_findings
from app.models.design_review import (
    DesignFinding,
    DesignReviewRequest,
    DesignReviewResponse,
    ReviewOverview,
    Severity,
)

APP_JS = Path(__file__).parents[1] / "frontend" / "app.js"


def score(*severities: Severity) -> float:
    return score_from_findings(
        [
            DesignFinding(
                severity=severity, category="Design", issue="x", impact="x", recommendation="x"
            )
            for severity in severities
        ]
    )


class ScoringTests(unittest.TestCase):
    def test_points_depend_on_severity(self) -> None:
        self.assertEqual(score(), 100)
        self.assertEqual(score("LOW"), 97.5)
        self.assertEqual(score("MEDIUM"), 95)
        self.assertEqual(score("MEDIUM", "MEDIUM", "LOW"), 87.5)
        self.assertEqual(score(*["HIGH"] * 4), 70)
        self.assertEqual(score(*["CRITICAL"] * 6), 40)

    def test_the_worst_finding_limits_the_score(self) -> None:
        self.assertEqual(score("HIGH"), 75)
        self.assertEqual(score("CRITICAL"), 50)
        self.assertEqual(score("LOW", "CRITICAL", "HIGH"), 50)

    def test_score_never_goes_below_zero(self) -> None:
        self.assertEqual(score(*["CRITICAL"] * 11), 0)

    def test_overall_score_is_a_rounded_average_limited_by_the_worst_finding(self) -> None:
        def review(findings: list[DesignFinding]) -> DesignReviewResponse:
            return DesignReviewResponse(
                score=score_from_findings(findings),
                summary="x",
                overview=ReviewOverview(
                    review_method="llm",
                    model="m",
                    understanding="x",
                    approach=[],
                    checks=[],
                    conclusion="x",
                ),
                findings=findings,
                recommendations=[],
            )

        def finding(severity: Severity) -> DesignFinding:
            return DesignFinding(
                severity=severity, category="Security", issue="x", impact="x", recommendation="x"
            )

        # One Low finding gives 97.5 and 100, which average to 98.75.
        for findings, expected in (
            ([], 100),
            ([finding("LOW")], 98.8),
            ([finding("CRITICAL")], 50),
        ):
            with self.subTest(expected=expected):
                result = _aggregate_results(
                    {
                        "request": DesignReviewRequest(diagram_text="A -> B"),
                        "agents_to_run": ["design", "security"],
                        "prepared_steps": [],
                        "agent_results": {
                            "design": review([]),
                            "security": review(findings),
                        },
                    }
                )
                self.assertEqual(result["final_response"].overall_score, expected)

    def test_page_explains_the_same_points(self) -> None:
        guide = re.search(r"loses points for every finding: (.*?)\. The", APP_JS.read_text())
        shown = {
            name.upper(): float(points)
            for points, name in re.findall(r"([\d.]+) for (\w+)", guide.group(1))
        }
        self.assertEqual(shown, SEVERITY_POINTS)
        limits = re.search(r"const SCORE_LIMITS = \{(.*?)\}", APP_JS.read_text())
        self.assertEqual(
            {name: int(limit) for name, limit in re.findall(r"(\w+): (\d+)", limits.group(1))},
            SCORE_LIMITS,
        )


if __name__ == "__main__":
    unittest.main()
