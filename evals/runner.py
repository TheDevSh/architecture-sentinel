from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from app import config
from app.agents.orchestrator import ReviewOrchestrator
from app.models.design_review import DesignReviewResponse
from app.models.validation import Provider, ReviewDepth
from app.services.review_prep import to_agent_request
from app.validators.pipeline import DiagramValidationPipeline
from evals.image_reading import grade_image_reading
from evals.judge import JUDGE_DEPTH, judge_findings, judge_provider_for
from evals.models import (
    AgentName,
    AgentResult,
    EvalReport,
    ImageReading,
    ReviewCase,
    ValidationCase,
    ValidationResult,
)
from evals.topics import matches_topic

# Each review case already fans out to five specialist calls, so keep this small
# to stay clear of provider rate limits.
MAX_PARALLEL_CASES = 4
MAX_PARALLEL_JUDGE_CALLS = 8


@contextmanager
def _llm_mode(enabled: bool) -> Iterator[None]:
    """Override .env so rules mode can never make a paid provider call."""
    previous = config.USE_LLM_REVIEWS
    config.USE_LLM_REVIEWS = enabled
    try:
        yield
    finally:
        config.USE_LLM_REVIEWS = previous


def run_evals(
    validation_cases: list[ValidationCase],
    review_cases: list[ReviewCase],
    depth: ReviewDepth = "standard",
    live: bool = False,
    judge: bool = False,
    provider: Provider = "openai",
) -> EvalReport:
    if judge and not live:
        raise ValueError("The judge needs a live run.")
    pipeline = DiagramValidationPipeline()
    orchestrator = ReviewOrchestrator()
    reviews: list[AgentResult] = []
    rejected: list[str] = []
    readings: list[ImageReading] = []

    with _llm_mode(live):
        if live:
            _require_key(provider, "the reviews")
        if judge:
            _require_key(judge_provider_for(provider), "the judge")

        # map() keeps dataset order, so reports stay comparable between runs.
        with ThreadPoolExecutor(MAX_PARALLEL_CASES) as pool:
            validation = list(
                pool.map(
                    lambda case: _run_validation_case(pipeline, case, depth, provider, live),
                    validation_cases,
                )
            )
            graded = pool.map(
                lambda case: _run_review_case(pipeline, orchestrator, case, depth, provider, live),
                review_cases,
            )
            for case, (results, reading) in zip(review_cases, graded, strict=True):
                if reading is not None:
                    readings.append(reading)
                if results is None:
                    rejected.append(case.id)
                else:
                    reviews.extend(results)

    report = EvalReport(
        mode="live" if live else "rules",
        review_depth=depth,
        provider=provider,
        model=config.model_for(provider, depth) if live else None,
        validation=validation,
        reviews=reviews,
        rejected_review_cases=rejected,
        image_readings=readings,
        review_inputs=[case.to_review_input() for case in review_cases],
    )
    return judge_report(report) if judge else report


def _require_key(provider: Provider, user: str) -> None:
    if not config.has_key(provider):
        name = config.PROVIDER_NAMES[provider]
        raise RuntimeError(f"No provider key is set for {name}, which {user} would use.")


def judge_report(report: EvalReport) -> EvalReport:
    """Return a copy of the report with fresh verdicts; reviews are not rerun."""
    judge_provider = judge_provider_for(report.provider)
    inputs = {item.id: item for item in report.review_inputs}
    missing = sorted({r.case_id for r in report.reviews} - inputs.keys())
    if missing:
        raise RuntimeError(f"The report has no input for: {', '.join(missing)}.")

    judged_report = report.model_copy(deep=True)
    judged_report.judge_model = config.model_for(judge_provider, JUDGE_DEPTH)
    with _llm_mode(True):
        _require_key(judge_provider, "the judge")
        with ThreadPoolExecutor(MAX_PARALLEL_JUDGE_CALLS) as pool:
            verdicts = pool.map(
                lambda r: judge_findings(inputs[r.case_id], r.findings, judge_provider),
                judged_report.reviews,
            )
            for result, judged in zip(judged_report.reviews, verdicts, strict=True):
                result.judged = judged or []
                result.judge_failed = judged is None
    return judged_report


def _run_validation_case(
    pipeline: DiagramValidationPipeline,
    case: ValidationCase,
    depth: ReviewDepth,
    provider: Provider,
    live: bool,
) -> ValidationResult:
    prepared = pipeline.prepare(case.to_request(depth, provider))
    return ValidationResult(
        case_id=case.id,
        should_accept=case.should_accept,
        accepted=prepared.validation.is_valid,
        llm_fallback=prepared.ai_error is not None,
    )


def _run_review_case(
    pipeline: DiagramValidationPipeline,
    orchestrator: ReviewOrchestrator,
    case: ReviewCase,
    depth: ReviewDepth,
    provider: Provider,
    live: bool,
) -> tuple[list[AgentResult] | None, ImageReading | None]:
    """Return one result per specialist, or None if the gate rejected the case."""
    prepared = pipeline.prepare(
        case.to_request(depth, provider, context=case.context)
    )
    reading = grade_image_reading(case, prepared.diagram_text)
    if not prepared.validation.is_valid:
        return None, reading
    response = orchestrator.review(to_agent_request(prepared), prepared)
    results = [
        grade_agent(case, agent, result, live)
        for agent, result in response.agent_results.items()
    ]
    return results, reading


def grade_agent(
    case: ReviewCase, agent: AgentName, result: DesignReviewResponse, live: bool
) -> AgentResult:
    issues = [finding.issue for finding in result.findings]
    expected = case.expected.get(agent, [])
    forbidden = case.forbidden.get(agent, [])

    def reported(topic: str) -> bool:
        return any(matches_topic(issue, topic) for issue in issues)

    return AgentResult(
        case_id=case.id,
        agent=agent,
        found=[topic for topic in expected if reported(topic)],
        missed=[topic for topic in expected if not reported(topic)],
        false_alarms={
            topic: [issue for issue in issues if matches_topic(issue, topic)]
            for topic in forbidden
            if reported(topic)
        },
        forbidden_count=len(forbidden),
        unlabelled_findings=[
            issue
            for issue in issues
            if not any(matches_topic(issue, t) for t in [*expected, *forbidden])
        ],
        findings=result.findings,
        # A failed call is "not assessed"; the summary prefix shows that.
        llm_fallback=live and not result.summary.startswith("LLM "),
    )
