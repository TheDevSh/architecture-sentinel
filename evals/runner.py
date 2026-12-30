from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager

from app import config
from app.agents.orchestrator import ReviewOrchestrator
from app.models.design_review import DesignReviewRequest, DesignReviewResponse
from app.models.validation import ReviewDepth
from app.services.review_prep import to_agent_request
from app.validators.pipeline import DiagramValidationPipeline
from evals.judge import judge_depth_for, judge_findings
from evals.models import (
    AgentName,
    AgentResult,
    EvalReport,
    ReviewCase,
    ReviewInput,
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
    previous = config.USE_LLM_REIVEWS
    config.USE_LLM_REIVEWS = enabled
    try:
        yield
    finally:
        config.USE_LLM_REIVEWS = previous


def _model_name(depth: ReviewDepth) -> str:
    if depth == "deep":
        return config.ANTHROPIC_MODEL_DEEP
    return config.OPENAI_MODELS_BY_DEPTH[depth]


def run_evals(
    validation_cases: list[ValidationCase],
    review_cases: list[ReviewCase],
    depth: ReviewDepth = "standard",
    live: bool = False,
    judge: bool = False,
) -> EvalReport:
    if judge and not live:
        raise ValueError("The judge needs a live run.")
    pipeline = DiagramValidationPipeline()
    orchestrator = ReviewOrchestrator()
    reviews: list[AgentResult] = []
    rejected: list[str] = []

    with _llm_mode(live):
        if live and not config.llm_enabled(depth):
            raise RuntimeError(f"No provider key is set for review depth '{depth}'.")
        if judge:
            _require_judge_key(depth)

        # map() keeps dataset order, so reports stay comparable between runs.
        with ThreadPoolExecutor(MAX_PARALLEL_CASES) as pool:
            validation = list(
                pool.map(
                    lambda case: _run_validation_case(pipeline, case, depth, live),
                    validation_cases,
                )
            )
            graded = pool.map(
                lambda case: _run_review_case(pipeline, orchestrator, case, depth, live),
                review_cases,
            )
            for case, results in zip(review_cases, graded, strict=True):
                if results is None:
                    rejected.append(case.id)
                else:
                    reviews.extend(results)

    report = EvalReport(
        mode="live" if live else "rules",
        review_depth=depth,
        model=_model_name(depth) if live else None,
        validation=validation,
        reviews=reviews,
        rejected_review_cases=rejected,
        review_inputs=[
            ReviewInput(id=c.id, diagram_text=c.diagram_text, context=c.context)
            for c in review_cases
        ],
    )
    return judge_report(report) if judge else report


def _require_judge_key(review_depth: ReviewDepth) -> None:
    judge_depth = judge_depth_for(review_depth)
    if not config.llm_enabled(judge_depth):
        raise RuntimeError(
            f"No provider key is set for the judge ({_model_name(judge_depth)})."
        )


def judge_report(report: EvalReport) -> EvalReport:
    """Return a copy of the report with fresh verdicts; reviews are not rerun."""
    judge_depth = judge_depth_for(report.review_depth)
    inputs = {item.id: item for item in report.review_inputs}
    missing = sorted({r.case_id for r in report.reviews} - inputs.keys())
    if missing:
        raise RuntimeError(f"The report has no input for: {', '.join(missing)}.")

    judged_report = report.model_copy(deep=True)
    judged_report.judge_model = _model_name(judge_depth)
    with _llm_mode(True):
        _require_judge_key(report.review_depth)
        with ThreadPoolExecutor(MAX_PARALLEL_JUDGE_CALLS) as pool:
            verdicts = pool.map(
                lambda r: judge_findings(inputs[r.case_id], r.findings, judge_depth),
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
    live: bool,
) -> ValidationResult:
    result = pipeline.prepare(
        DesignReviewRequest(
            diagram_text=case.diagram_text,
            review_depth=depth,
            use_llm_validator=live,
        )
    ).validation
    return ValidationResult(
        case_id=case.id,
        should_accept=case.should_accept,
        accepted=result.is_valid,
        llm_fallback=any(
            reason.startswith("LLM validator requested but unavailable")
            for reason in result.reasons
        ),
    )


def _run_review_case(
    pipeline: DiagramValidationPipeline,
    orchestrator: ReviewOrchestrator,
    case: ReviewCase,
    depth: ReviewDepth,
    live: bool,
) -> list[AgentResult] | None:
    """Return one result per specialist, or None if the gate rejected the case."""
    prepared = pipeline.prepare(
        DesignReviewRequest(
            diagram_text=case.diagram_text,
            context=case.context,
            review_depth=depth,
            use_llm_validator=False,
        )
    )
    if not prepared.validation.is_valid:
        return None
    response = orchestrator.review(to_agent_request(prepared), prepared)
    return [
        grade_agent(case, agent, result, live)
        for agent, result in response.agent_results.items()
    ]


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
        # Agents degrade to rules silently; the summary prefix is the only signal.
        llm_fallback=live and not result.summary.startswith("LLM "),
    )
