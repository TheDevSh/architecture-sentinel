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
from app.services.diagram_facts import read_diagram_facts
from app.services.llm import _build_chat_model
from evals.__main__ import main
from evals.image_reading import grade_image_reading
from evals.judge import FindingVerdict, JudgeOutput, judge_provider_for, judge_findings
from evals.models import (
    DATASET_DIR,
    DIAGRAM_DIR,
    ReviewCase,
    ValidationCase,
    load_review_cases,
    load_validation_cases,
)
from evals.runner import grade_agent, run_evals
from evals.topics import matches_topic

DIAGRAM = "Client -> API Gateway -> Order Service -> PostgreSQL"
# Small text cases keep these tests fast; images need OCR.
SIMPLE_CASES = [
    case
    for case in load_review_cases()
    if case.complexity == "simple" and not case.image_file
]
TEXT_VALIDATION_CASES = [case for case in load_validation_cases() if not case.image_file]


class FakeChatModel:
    def __init__(self, *, model: str, **_kwargs: object) -> None:
        self.model = model

    def with_structured_output(self, schema: type, **_kwargs: object) -> RunnableLambda:
        if schema is DiagramValidationLLMOutput:
            return RunnableLambda(
                lambda _: schema(is_valid=True, score=100, reasons=[], summary="ok")
            )
        return RunnableLambda(
            lambda _: schema(
                understanding="ok", checks=[], findings=[], summary="ok"
            )
        )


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
        return RunnableLambda(
            lambda _: schema(
                understanding="ok", checks=[], findings=[FINDING], summary="ok"
            )
        )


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


def run_cli(*args: str, report_dir: Path | None = None) -> tuple[int, str]:
    output = io.StringIO()
    with (
        tempfile.TemporaryDirectory() as temporary,
        patch("evals.__main__.REPORT_DIR", report_dir or Path(temporary)),
        contextlib.redirect_stdout(output),
        contextlib.redirect_stderr(output),
    ):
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
            ("claims_no_queue", "No asynchronous processing component is visible.", True),
            ("claims_no_queue", "Lack of async decoupling for retryable work.", True),
            ("claims_no_queue", "Lack of async decoupling for the Payment Service.", False),
            ("claims_no_queue", "Every step is a blocking call.", False),
            ("claims_no_queue", "Cart, Tax and Stock form a synchronous circular dependency.", False),
            ("claims_no_queue", "Orders are queued twice and no owner is shown.", False),
            ("missing_cache", "There is no caching layer.", True),
            ("missing_cache", "DNS does not forward the CDN's traffic.", False),
            ("missing_cache", "The CDN sends traffic to DNS, which does not forward requests.", False),
            ("database_not_redundant", "The database has no replica.", True),
            ("database_not_redundant", "Database replication runs in one direction only.", False),
            ("database_not_redundant", "The database is a single instance.", True),
            (
                "database_not_redundant",
                "No backup of the database is shown. The standby and failover do not replace one.",
                False,
            ),
            ("claims_no_queue", "No dead-letter queue is shown.", False),
            ("missing_cache", "No flow shows the CDN reading from storage.", False),
            ("missing_health_checks", "Services expose health checks, but no alerts are shown.", False),
            ("missing_health_checks", "No health checks are shown.", True),
            ("missing_fault_isolation", "Calls are retried, but no idempotency key is shown.", False),
            ("missing_fault_isolation", "Retries: protection against repeating it is not shown.", False),
            ("missing_fault_isolation", "No timeout or idempotency key is shown.", True),
            ("redundant_databases", "Database A and B hold the same order rows.", True),
            ("users_wait_for_slow_work", "Users wait until the email is sent.", True),
            ("unhandled_traffic_spikes", "Traffic spikes, but each service is a single instance.", True),
            ("unhandled_traffic_spikes", "Each service is a single instance.", False),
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
            ("users_wait_for_slow_work", "Services call each other over HTTP.", False),
            ("missing_autoscaling", "Eight GPU nodes running all week.", True),
            (
                "analytics_on_transactional_store",
                "Managers query the Web Orders Database, slowing checkout.",
                True,
            ),
            ("no_local_buffer", "Devices do not store data locally.", True),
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

    def test_new_topics_match_the_problem_and_not_its_neighbours(self) -> None:
        cases = {
            "circular_dependency": (
                "Pricing -> Promotions -> Inventory -> Pricing is a circular dependency.",
                "Checkout depends on Pricing.",
            ),
            "shared_database": (
                "Seller API and Inventory Service both write to Stock Aurora.",
                "Orders Aurora is a bottleneck.",
            ),
            "missing_backup": ("No backups are shown.", "Backups are slow."),
            "backup_weakness": (
                "Backup tapes stay in the same room as the servers.",
                "Nightly backups slow the database.",
            ),
            "analytics_on_transactional_store": (
                "Store reports query the production Web Orders Database.",
                "Finance dashboards read the Sales Mart.",
            ),
            "no_raw_copy": ("No raw copy of source data is kept.", "Raw files are large."),
            "full_reload": ("Jobs reload all history nightly.", "Jobs run nightly."),
            "duplicate_side_effects": (
                "Retrying a transfer can debit the customer twice.",
                "Transfers have no timeout.",
            ),
            "training_serving_skew": (
                "Training and serving compute features differently.",
                "Training runs on a fixed GPU pool.",
            ),
            "no_model_rollback": (
                "The model is overwritten with no previous version.",
                "The model is slow to load.",
            ),
            "not_reproducible": (
                "The notebook is run by hand.",
                "The spreadsheet is hard to read.",
            ),
            "personal_data_exposed": (
                "Customer payment history is emailed as CSV files.",
                "Customer data grows quickly.",
            ),
            "ignores_document_permissions": (
                "The Retriever ignores SharePoint permissions.",
                "The Retriever returns too many chunks.",
            ),
            "single_model_provider": (
                "There is no fallback for the Hosted LLM.",
                "The Hosted LLM is expensive.",
            ),
            "prompt_injection": (
                "Text from public websites reaches the model context.",
                "The model context grows without summarizing.",
            ),
            "unsandboxed_tools": (
                "The Shell tool runs any command as root.",
                "The Browser tool is slow.",
            ),
            "unbounded_agent_loop": (
                "The control loop has no step limit.",
                "The control loop calls the Planner.",
            ),
            "no_human_approval": (
                "The Deploy tool releases without human approval.",
                "The Deploy tool has no rollback.",
            ),
            "sync_conflicts": (
                "The last upload silently replaces earlier edits.",
                "Uploads are slow on mobile networks.",
            ),
            "secret_in_client": (
                "The storage key is embedded in the app.",
                "The app uploads large photos.",
            ),
            "shared_credentials": (
                "All sensors share one MQTT password.",
                "Sensors report too often.",
            ),
            "broker_not_redundant": (
                "Mosquitto runs on a single virtual machine.",
                "Mosquitto traffic is unencrypted.",
            ),
            "no_local_buffer": (
                "Readings are lost when the link is down.",
                "Readings arrive every 30 seconds.",
            ),
            "shared_storage_failure": (
                "Both Oracle servers depend on the same Storage Array.",
                "Oracle Primary has no standby.",
            ),
            "manual_failover": (
                "Failover to the standby is manual.",
                "The standby is too small.",
            ),
            "single_site": (
                "All servers are in one server room.",
                "The ward network is flat.",
            ),
            "single_site_link": (
                "A single VPN tunnel reaches the mainframe.",
                "The mainframe is slow.",
            ),
        }
        for topic, (problem, neighbour) in cases.items():
            with self.subTest(topic=topic):
                self.assertTrue(matches_topic(problem, topic))
                self.assertFalse(matches_topic(neighbour, topic))

    def test_dataset_covers_formats_and_complexity(self) -> None:
        cases = load_review_cases()
        self.assertEqual({c.complexity for c in cases}, {"simple", "moderate", "rich"})
        self.assertEqual(
            {c.format for c in cases},
            {"arrow", "mermaid", "plantuml", "graphviz", "image", "text+image"},
        )
        # The same design in every format must keep the same labels.
        booking = [c for c in cases if c.id.startswith("booking-")]
        self.assertEqual(len(booking), 6)
        for case in booking:
            self.assertEqual(case.context, booking[0].context)
            self.assertEqual(case.expected, booking[0].expected)
            self.assertEqual(case.forbidden, booking[0].forbidden)

    def test_prompt_examples_do_not_appear_in_the_datasets(self) -> None:
        text = " ".join(
            path.read_text().lower()
            for path in DATASET_DIR.rglob("*")
            if path.suffix in {".json", ".mmd", ".puml", ".dot", ".txt"}
        )
        for name in ("nats", "envoy", "okta", "cache rewards", "traefik", "dagster"):
            self.assertNotRegex(text, rf"\b{name}\b")

    def test_image_connections_are_scored_with_direction(self) -> None:
        case = next(c for c in load_review_cases() if c.id == "aws-three-tier-image")
        reading = grade_image_reading(
            case,
            "AWS WAF -> Amazon Route 53\n"
            "AWS WAF -> Amazon CloudFront [content <-> cache]\n"
            "EC2 Instances [application servers] -> Amazon EFS\n"
            "Amazon S3 -> Amazon EFS",
        )
        assert reading is not None
        self.assertEqual(reading.connections_total, 15)
        self.assertEqual(reading.connections_read, 2)
        self.assertEqual(reading.connections_reversed, ["Amazon Route 53 -> AWS WAF"])
        self.assertEqual(reading.connections_not_in_source, ["Amazon S3 -> Amazon EFS"])

    def test_every_image_source_scores_full_marks_against_itself(self) -> None:
        for case in load_review_cases():
            if not case.image_file:
                continue
            with self.subTest(case=case.id):
                lines = [
                    f"{c.source} {'<->' if c.two_way else '->'} {c.target}"
                    for c in read_diagram_facts(case.image_source).connections
                ]
                reading = grade_image_reading(case, "\n".join(lines))
                assert reading is not None
                self.assertEqual(reading.connections_read, reading.connections_total)
                self.assertEqual(reading.connections_not_in_source, [])

    def test_security_topics_know_sign_in_and_plain_http(self) -> None:
        for issue, topic, expected in (
            ("No sign-in is shown for agents.", "missing_auth", True),
            ("Users sign in with Okta.", "missing_auth", False),
            ("Service authentication is not shown for the Gateway calls.", "missing_auth", False),
            ("Anyone can call every endpoint.", "missing_auth", True),
            ("Search shows private files to unauthorized employees.", "missing_auth", False),
            ("Authentication for the Cart → Stock calls is not shown.", "missing_auth", False),
            ("Authentication of services to each other is not shown.", "missing_auth", False),
            ("Authentication between the Cart and Stock services is not shown.", "missing_auth", False),
            ("It is not shown how a shopper signs in.", "missing_auth", True),
            (
                "Authentication between the Cart and Stock services is not shown. "
                "Users sign in at the gateway.",
                "missing_auth",
                False,
            ),
            ("Authentication between users and the API is not shown.", "missing_auth", True),
            (
                "TLS is stated, but how the services prove identity to each other is not shown.",
                "missing_transit_encryption",
                False,
            ),
            ("No authentication for users, or for services to each other.", "missing_auth", True),
            ("All calls use HTTP.", "missing_encryption", True),
            ("The Cart-to-Stock link is labelled HTTP.", "missing_encryption", True),
            ("All calls use HTTPS.", "missing_encryption", False),
            ("The client link uses HTTP.", "missing_client_encryption", True),
            ("The API Gateway-to-Cart link is labelled HTTP.", "missing_client_encryption", False),
        ):
            with self.subTest(issue=issue, topic=topic):
                self.assertEqual(matches_topic(issue, topic), expected)

    def test_single_zone_topic(self) -> None:
        self.assertTrue(
            matches_topic("Services run in a single availability zone.", "single_zone")
        )
        self.assertFalse(matches_topic("No second region is shown.", "single_zone"))

    def test_reporting_the_shared_payments_database_is_not_a_false_alarm(self) -> None:
        case = next(c for c in load_review_cases() if c.id == "aws-bank-payments-image")
        issue = "All six services share a single database, Amazon RDS."
        self.assertIn("shared_database", case.expected["design"])
        self.assertTrue(matches_topic(issue, "shared_database"))
        for topic in case.forbidden["design"]:
            self.assertFalse(matches_topic(issue, topic), topic)

    def test_rejects_unusable_diagrams(self) -> None:
        for fields in (
            {},
            {"image_file": "missing.png"},
            {"diagram_text": DIAGRAM, "diagram_file": "booking.txt"},
        ):
            with self.subTest(fields=fields), self.assertRaises(ValidationError):
                ValidationCase(id="x", should_accept=True, **fields)

    def test_every_diagram_file_is_used_and_every_image_has_a_source(self) -> None:
        used: set[str] = set()
        for case in [*load_validation_cases(), *load_review_cases()]:
            if case.diagram_file:
                used.add(case.diagram_file)
            if case.image_file:
                used |= {case.image_file, f"{Path(case.image_file).stem}.mmd"}
        self.assertEqual({path.name for path in DIAGRAM_DIR.iterdir()}, used)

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
                "evals.__main__",
                load_review_cases=lambda: SIMPLE_CASES,
                load_validation_cases=lambda: TEXT_VALIDATION_CASES,
            )
        )
        self.enterContext(
            patch.multiple(
                config,
                USE_LLM_REVIEWS=True,
                OPENAI_API_KEY="test-key",
                ANTHROPIC_API_KEY="test-key",
            )
        )

    def test_rules_mode_never_builds_a_model_even_if_env_enables_llm(self) -> None:
        with (
            patch("app.services.llm.ChatOpenAI") as openai,
            patch("app.services.llm.ChatAnthropic") as anthropic,
        ):
            report = run_evals(TEXT_VALIDATION_CASES, SIMPLE_CASES)
        openai.assert_not_called()
        anthropic.assert_not_called()
        self.assertEqual(report.rejected_review_cases, [])
        self.assertEqual(len(report.reviews), 5 * len(SIMPLE_CASES))
        self.assertTrue(config.USE_LLM_REVIEWS)

    def test_image_case_is_read_reviewed_and_judged_against_its_source(self) -> None:
        case = next(c for c in load_review_cases() if c.id == "booking-image")
        report = run_evals([], [case])
        self.assertEqual(report.rejected_review_cases, [])
        self.assertEqual(len(report.reviews), 5)
        reading = report.image_readings[0]
        self.assertGreater(reading.components_read, len(reading.components_missed))
        self.assertEqual(report.review_inputs[0].format, "image")
        self.assertIn("Booking --> Pay", report.review_inputs[0].diagram_text)

    def test_filters_run_only_matching_review_cases(self) -> None:
        code, output = run_cli("--case", "sync-chain")
        self.assertEqual(code, 0, output)
        self.assertIn("Validation gate accuracy: n/a", output)
        self.assertNotIn("bare-checkout", output)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            main(["--complexity", "rich"])  # Only simple cases are loaded here.

    def test_live_run_scores_the_model(self) -> None:
        with patch("app.services.llm.ChatOpenAI", side_effect=FakeChatModel):
            code, output = run_cli("--live", "--depth", "basic")
        self.assertEqual(code, 0, output)
        self.assertIn("Mode: live", output)

    def test_only_live_runs_are_saved_by_default(self) -> None:
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary) / "evals"
            run_cli("--case", "sync-chain", report_dir=directory)
            self.assertFalse(directory.exists())
            with patch("app.services.llm.ChatOpenAI", side_effect=FakeChatModel):
                for _ in range(2):
                    run_cli("--live", "--case", "sync-chain", report_dir=directory)
            self.assertEqual(len(list(directory.glob("live-openai-standard-*.json"))), 2)

    def test_live_run_fails_when_calls_fail(self) -> None:
        with (
            patch("app.services.llm.ChatOpenAI", side_effect=FailingChatModel),
            self.assertLogs("app", "WARNING"),
        ):
            code, output = run_cli("--live", "--depth", "basic")
        self.assertEqual(code, 1)
        self.assertIn("live call(s) failed", output)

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
        self.assertEqual(judge_provider_for("openai"), "anthropic")
        self.assertEqual(judge_provider_for("anthropic"), "openai")
        code, output = self.run_judged(JudgeChatModel)
        self.assertEqual(code, 0, output)
        self.assertIn(f"Judge: {config.MODELS['anthropic']['standard']}", output)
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
            del old["review_inputs"], old["provider"]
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
            self.assertEqual(judge_findings(SIMPLE_CASES[0].to_review_input(), [], "anthropic"), [])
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
