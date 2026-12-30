import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from langchain_core.runnables import RunnableLambda
from pydantic import ValidationError

from app import config
from app.models.design_review import DesignFinding, DesignReviewResponse
from app.models.validation import DiagramValidationLLMOutput
from app.services.llm import _build_chat_model
from evals.__main__ import main
from evals.judge import FindingVerdict, JudgeOutput, judge_depth_for, judge_findings
from evals.models import ReviewCase, load_review_cases, load_validation_cases
from evals.runner import grade_agent, run_evals
from evals.topics import matches_topic

DIAGRAM = "Client -> API Gateway -> Order Service -> PostgreSQL"


class FakeChatModel:
    def __init__(self, *, model: str, **_kwargs: object) -> None:
        self.model = model

    def with_structured_output(self, schema: type, **_kwargs: object) -> RunnableLambda:
        if schema is DiagramValidationLLMOutput:
            return RunnableLambda(
                lambda _: schema(is_valid=True, score=100, reasons=[], summary="ok")
            )
        return RunnableLambda(lambda _: schema(summary="ok", findings=[]))


class FailingChatModel(FakeChatModel):
    def with_structured_output(self, schema: type, **_kwargs: object) -> RunnableLambda:
        def fail(_: object) -> None:
            raise ConnectionError("provider down")

        return RunnableLambda(fail)


FINDING = DesignFinding(
    severity="LOW", category="x", issue="Uses {one} zone", impact="", recommendation=""
)


class FindingChatModel(FakeChatModel):
    """Reviewer that always reports FINDING."""

    def with_structured_output(self, schema: type, **kwargs: object) -> RunnableLambda:
        if schema is DiagramValidationLLMOutput:
            return super().with_structured_output(schema, **kwargs)
        return RunnableLambda(lambda _: schema(summary="ok", findings=[FINDING]))


class JudgeChatModel(FakeChatModel):
    verdict = "unsupported"
    numbers = (1,)

    def with_structured_output(self, schema: type, **_kwargs: object) -> RunnableLambda:
        def respond(prompt: object) -> JudgeOutput:
            assert schema is JudgeOutput
            assert "1. Issue: Uses {one} zone" in prompt.to_string()
            return JudgeOutput(
                verdicts=[
                    FindingVerdict(finding_number=n, reason="why", verdict=self.verdict)
                    for n in self.numbers
                ]
            )

        return RunnableLambda(respond)


class IncompleteJudgeChatModel(JudgeChatModel):
    numbers = ()


def run_cli(*args: str) -> tuple[int, str]:
    output = io.StringIO()
    with contextlib.redirect_stdout(output), contextlib.redirect_stderr(output):
        code = main(list(args))
    return code, output.getvalue()


class GradingTests(unittest.TestCase):
    def test_topic_needs_absence_and_subject(self) -> None:
        self.assertTrue(matches_topic("API lacks authentication", "missing_auth"))
        self.assertFalse(
            matches_topic("Auth Service is a single point of failure", "missing_auth")
        )

    def test_narrow_topics_skip_partial_concerns(self) -> None:
        cases = (
            ("no_async_anywhere", "No asynchronous processing component is visible.", True),
            ("no_async_anywhere", "Lack of async decoupling for retryable work.", True),
            ("no_async_anywhere", "Lack of async decoupling for the Payment Service.", False),
            ("missing_async", "Lack of async decoupling for the Payment Service.", True),
            ("missing_client_encryption", "Missing encryption between Client and CDN", True),
            ("missing_client_encryption", "Missing encryption between services", False),
            ("missing_client_encryption", "No TLS for internal communications", False),
            ("missing_transit_encryption", "No encryption in transit or at rest", True),
            ("missing_transit_encryption", "No encryption at rest", False),
            ("missing_load_balancer", "Redis cache is a single instance.", False),
            ("missing_load_balancer", "No load balancer is described.", True),
            ("missing_fault_isolation", "Lack of decoupling for retryable work", False),
            ("missing_timeouts_or_retries", "No circuit breakers", False),
            ("missing_timeouts_or_retries", "No circuit breakers or retries", True),
        )
        for topic, issue, expected in cases:
            with self.subTest(topic=topic, issue=issue):
                self.assertEqual(matches_topic(issue, topic), expected)

    def test_grades_hits_misses_false_alarms_and_unlabelled(self) -> None:
        case = ReviewCase(
            id="case",
            diagram_text=DIAGRAM,
            expected={"security": ["missing_auth", "exposed_database"]},
            forbidden={"security": ["missing_encryption"]},
        )
        findings = [
            DesignFinding(
                severity="HIGH", category="Security", issue=issue, impact="", recommendation=""
            )
            for issue in ("No authentication", "TLS is missing", "Secrets are hardcoded")
        ]
        response = DesignReviewResponse(
            score=64, summary="LLM security review: x", findings=findings, recommendations=[]
        )
        result = grade_agent(case, "security", response, live=True)
        self.assertEqual(result.found, ["missing_auth"])
        self.assertEqual(result.missed, ["exposed_database"])
        self.assertEqual(
            result.false_alarms, {"missing_encryption": ["TLS is missing"]}
        )
        self.assertEqual(result.unlabelled_findings, ["Secrets are hardcoded"])
        self.assertFalse(result.llm_fallback)

    def test_rejects_bad_labels(self) -> None:
        with self.assertRaises(ValidationError):
            ReviewCase(id="x", diagram_text=DIAGRAM, expected={"cost": ["typo"]})
        with self.assertRaises(ValidationError):
            ReviewCase(
                id="x",
                diagram_text=DIAGRAM,
                expected={"cost": ["missing_cache"]},
                forbidden={"cost": ["missing_cache"]},
            )

    def test_dataset_ids_are_unique(self) -> None:
        for cases in (load_validation_cases(), load_review_cases()):
            ids = [case.id for case in cases]
            self.assertEqual(len(ids), len(set(ids)))


class RunnerTests(unittest.TestCase):
    def setUp(self) -> None:
        _build_chat_model.cache_clear()
        self.addCleanup(_build_chat_model.cache_clear)
        self.enterContext(
            patch.multiple(
                config,
                USE_LLM_REIVEWS=True,
                OPENAI_API_KEY="test-key",
                ANTHROPIC_API_KEY="test-key",
            )
        )

    def test_rules_mode_never_builds_a_model_even_if_env_enables_llm(self) -> None:
        with (
            patch("app.services.llm.ChatOpenAI") as openai,
            patch("app.services.llm.ChatAnthropic") as anthropic,
        ):
            report = run_evals(load_validation_cases(), load_review_cases())
        openai.assert_not_called()
        anthropic.assert_not_called()
        self.assertEqual(report.rejected_review_cases, [])
        self.assertEqual(len(report.reviews), 5 * len(load_review_cases()))
        self.assertTrue(config.USE_LLM_REIVEWS)

    def test_live_run_scores_the_model(self) -> None:
        with patch("app.services.llm.ChatOpenAI", side_effect=FakeChatModel):
            code, output = run_cli("--live", "--depth", "basic")
        self.assertEqual(code, 0, output)
        self.assertIn("Mode: live", output)

    def test_live_run_fails_when_calls_fall_back_to_rules(self) -> None:
        with (
            patch("app.services.llm.ChatOpenAI", side_effect=FailingChatModel),
            self.assertLogs("app", "WARNING"),
        ):
            code, output = run_cli("--live", "--depth", "basic")
        self.assertEqual(code, 1)
        self.assertIn("fell back to rules", output)

    def test_live_run_needs_a_key(self) -> None:
        with patch.object(config, "OPENAI_API_KEY", ""):
            code, output = run_cli("--live")
        self.assertEqual(code, 2)
        self.assertIn("No provider key", output)

    def run_judged(self, judge: type, *args: str) -> tuple[int, str]:
        with (
            patch("app.services.llm.ChatOpenAI", side_effect=FindingChatModel),
            patch("app.services.llm.ChatAnthropic", side_effect=judge),
        ):
            return run_cli("--live", "--judge", "--depth", "basic", *args)

    def test_judge_uses_other_provider_and_reports_ungrounded(self) -> None:
        self.assertEqual(judge_depth_for("basic"), "deep")
        self.assertEqual(judge_depth_for("standard"), "deep")
        self.assertEqual(judge_depth_for("deep"), "standard")
        code, output = self.run_judged(JudgeChatModel)
        self.assertEqual(code, 0, output)
        self.assertIn(f"Judge: {config.ANTHROPIC_MODEL_DEEP}", output)
        self.assertIn("100% (16/16)", output)  # 8 cases x 2 Basic specialists
        self.assertEqual(self.run_judged(JudgeChatModel, "--max-ungrounded", "0.5")[0], 1)

    def test_judge_failures_fail_the_run(self) -> None:
        for judge in (FailingChatModel, IncompleteJudgeChatModel):
            _build_chat_model.cache_clear()
            with self.subTest(judge=judge.__name__), self.assertLogs("evals", "WARNING"):
                code, output = self.run_judged(judge)
                self.assertEqual(code, 1)
                self.assertIn("the judge failed on 16 result(s)", output)

    def test_judges_saved_report_without_rerunning_reviews(self) -> None:
        path = Path(self.enterContext(tempfile.TemporaryDirectory())) / "report.json"
        with patch("app.services.llm.ChatOpenAI", side_effect=FindingChatModel):
            code, output = run_cli("--live", "--depth", "basic", "--output", str(path))
        self.assertEqual(code, 0, output)
        saved = path.read_text()

        _build_chat_model.cache_clear()
        with (
            patch("app.services.llm.ChatOpenAI") as openai,
            patch("app.services.llm.ChatAnthropic", side_effect=JudgeChatModel),
        ):
            code, output = run_cli("--judge-report", str(path))
            self.assertEqual(code, 0, output)
            self.assertIn("100% (16/16)", output)
            self.assertNotIn("warning", output)
            self.assertEqual(path.read_text(), saved)

            old = json.loads(saved)
            del old["review_inputs"]
            path.write_text(json.dumps(old))
            code, output = run_cli("--judge-report", str(path))
            self.assertEqual(code, 0, output)
            self.assertIn("predates stored inputs", output)
        openai.assert_not_called()

    def test_judge_report_rejects_bad_input(self) -> None:
        directory = Path(self.enterContext(tempfile.TemporaryDirectory()))
        bad = directory / "bad.json"
        bad.write_text("{}")
        for path in (bad, directory / "missing.json"):
            with self.subTest(path=path.name):
                self.assertEqual(run_cli("--judge-report", str(path))[0], 2)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            main(["--judge-report", str(bad), "--live"])

    def test_judge_skips_empty_reviews(self) -> None:
        with patch("app.services.llm.ChatAnthropic") as anthropic:
            self.assertEqual(judge_findings(load_review_cases()[0], [], "deep"), [])
        anthropic.assert_not_called()

    def test_judge_needs_live_mode_and_its_own_key(self) -> None:
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            main(["--judge"])
        with (
            patch.object(config, "ANTHROPIC_API_KEY", ""),
            patch("app.services.llm.ChatOpenAI") as openai,
        ):
            code, output = run_cli("--live", "--judge")
        self.assertEqual(code, 2)
        self.assertIn("judge", output)
        openai.assert_not_called()

    def test_thresholds_set_exit_code(self) -> None:
        self.assertEqual(run_cli("--min-recall", "0")[0], 0)
        self.assertEqual(run_cli("--min-recall", "1.01")[0], 1)
        self.assertEqual(run_cli("--max-false-alarms", "-0.01")[0], 1)


if __name__ == "__main__":
    unittest.main()
