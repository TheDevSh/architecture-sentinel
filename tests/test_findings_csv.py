import csv
import io
import json
import shutil
import subprocess
import unittest
from pathlib import Path

SCRIPT = Path(__file__).parents[1] / "frontend" / "findings_csv.js"


def to_csv(findings: list[dict[str, object]]) -> list[list[str]]:
    code = f"{SCRIPT.read_text()}\nprocess.stdout.write(findingsToCsv({json.dumps(findings)}));"
    result = subprocess.run(
        ["node", "-"], input=code.encode(), capture_output=True, check=True
    )
    return list(csv.reader(io.StringIO(result.stdout.decode(), newline="")))


@unittest.skipUnless(shutil.which("node"), "needs Node.js")
class FindingsCsvTests(unittest.TestCase):
    def test_text_survives_commas_quotes_and_new_lines(self) -> None:
        issue = 'Orders, stock and "carts" share a café database.\nBoth write to it.'
        rows = to_csv(
            [
                {
                    "severity": "HIGH",
                    "category": "Design",
                    "issue": issue,
                    "impact": "Coupled",
                    "recommendation": "Split it",
                    "standards": ["DES-01", "DES-02"],
                }
            ]
        )
        self.assertEqual(
            rows,
            [
                ["Severity", "Category", "Finding", "Impact", "Recommendation", "Standards"],
                ["HIGH", "Design", issue, "Coupled", "Split it", "DES-01; DES-02"],
            ],
        )

    def test_formulas_become_plain_text(self) -> None:
        for text in ("=1+1", "+1", "-1", "@SUM(A1)", "\t=1+1"):
            with self.subTest(text=text):
                self.assertEqual(to_csv([{"issue": text}])[1][2], f"'{text}")


if __name__ == "__main__":
    unittest.main()
