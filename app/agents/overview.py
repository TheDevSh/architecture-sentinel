"""Builds the explanation that accompanies a review. No LLM calls happen here."""

from collections import Counter
from collections.abc import Sequence

from app import config
from app.agents.scoring import SEVERITY_ORDER, sort_findings
from app.models.agent_review import AgentLLMOutput
from app.models.design_review import (
    ArchitectureReviewResponse,
    DesignFinding,
    DesignReviewRequest,
    DesignReviewResponse,
    ReviewCheck,
    ReviewOverview,
    SpecialistCheck,
)
from app.models.validation import PreparedReviewInput
from app.services.answer_cache import AnswerLog
from app.services.diagram_facts import read_diagram_facts
from app.services.standards import cited_standards

MAX_LISTED_COMPONENTS = 12


def llm_overview(
    specialist: str,
    request: DesignReviewRequest,
    output: AgentLLMOutput,
    findings: list[DesignFinding],
) -> ReviewOverview:
    model = config.model_for(request.provider, request.review_depth)
    return ReviewOverview(
        review_method="llm",
        model=model,
        understanding=output.understanding,
        approach=[f"The {specialist} specialist reviewed it with {model}."],
        checks=_label(specialist, output.checks),
        conclusion=output.summary,
        standards=cited_standards(findings),
    )


def rules_overview(
    specialist: str,
    request: DesignReviewRequest,
    checks: list[SpecialistCheck],
    findings: list[DesignFinding],
) -> ReviewOverview:
    return ReviewOverview(
        review_method="rules",
        understanding=_describe_input(request),
        approach=[
            f"The {specialist} specialist used keyword rules"
            f"{_why_no_ai(request)}. {_RULES_LIMIT}"
        ],
        checks=checks,
        conclusion=_conclude(findings, checks),
        standards=cited_standards(findings),
    )


def not_assessed(specialist: str, request: DesignReviewRequest) -> DesignReviewResponse:
    """For a failed AI call, or a specialist that has no useful rules."""
    name = "Cost risks" if specialist == "cost" else specialist.capitalize()
    verb = "were" if specialist == "cost" else "was"
    reason = f"{name} {verb} not assessed{_why_no_ai(request)}."
    overview = ReviewOverview(
        review_method="none",
        understanding=_describe_input(request),
        approach=[reason],
        checks=[
            SpecialistCheck(
                specialist=specialist,
                area=name,
                looked_for=f"Everything the {specialist} specialist covers.",
                result="not_assessed",
            )
        ],
        conclusion=reason,
    )
    return DesignReviewResponse(
        agent=f"{specialist}-agent",
        score=None,
        summary=reason,
        overview=overview,
        findings=[],
        recommendations=[],
    )


def full_overview(
    request: DesignReviewRequest,
    agent_results: dict[str, DesignReviewResponse],
    findings: list[DesignFinding],
    prepared_steps: list[str],
) -> ReviewOverview:
    overviews = {
        name: result.overview
        for name, result in agent_results.items()
        if result.overview is not None
    }
    by_llm = [n for n, o in overviews.items() if o.review_method == "llm"]
    by_rules = [n for n, o in overviews.items() if o.review_method == "rules"]

    skipped = [o for o in overviews.values() if o.review_method == "none"]
    ran = [name for name in agent_results if name in (*by_llm, *by_rules)]

    model = config.model_for(request.provider, request.review_depth) if by_llm else None

    approach = [*prepared_steps]
    if ran:
        approach.append(f"Ran {_count(len(ran), 'specialist')} in parallel: {_join(ran)}.")
    if by_llm:
        approach.append(f"Reviewed with {model}: {_join(by_llm)}.")
    if by_rules:
        approach.append(
            f"Reviewed with keyword rules{_why_no_ai(request)}: {_join(by_rules)}. "
            f"{_RULES_LIMIT}"
        )
    approach.extend(overview.conclusion for overview in skipped)
    if ran:
        approach.append("Merged the findings and sorted them by severity.")

    # Prefer an AI reading of the system; design has the broadest view.
    source = next(iter(sorted(by_llm, key=lambda name: name != "design")), None)
    all_checks = [check for overview in overviews.values() for check in overview.checks]
    return ReviewOverview(
        not_assessed=[name for name, overview in overviews.items() if _nothing_assessed(overview)],
        review_method="llm" if by_llm else "rules" if by_rules else "none",
        model=model,
        understanding=(
            overviews[source].understanding if source else _describe_input(request)
        ),
        approach=approach,
        checks=all_checks,
        conclusion=(
            _conclude(findings, all_checks)
            if ran
            else f"Nothing was assessed{_why_no_ai(request)}."
        ),
        standards=cited_standards(findings),
    )


def preparation_steps(prepared: PreparedReviewInput) -> list[str]:
    detected = prepared.validation.detected_format
    if not prepared.image_parsed:
        source = f"Read the diagram as {_FORMAT_NAMES.get(detected or '', 'text')}."
    elif detected == "image":
        source = (
            "Used the text read from the uploaded image, after you checked it."
            if prepared.image_text_checked
            else "Extracted the diagram text from the uploaded image."
        )
    else:
        source = (
            f"Read the diagram as {_FORMAT_NAMES.get(detected or '', 'text')} and "
            "added text extracted from the uploaded image."
        )
    return [
        source,
        "Confirmed it looks like a system architecture "
        f"(validation score {prepared.validation.score}/100).",
    ]


def with_preparation(
    response: DesignReviewResponse, prepared: PreparedReviewInput
) -> DesignReviewResponse:
    """Put the input-handling steps in front of a single specialist's own step."""
    if response.overview is None:
        return response
    approach = [*preparation_steps(prepared), *response.overview.approach]
    overview = response.overview.model_copy(update={"approach": approach})
    return response.model_copy(update={"overview": overview})


def with_reuse[Response: (DesignReviewResponse, ArchitectureReviewResponse)](
    response: Response, log: AnswerLog
) -> Response:
    """Say how much of the review came from earlier AI answers."""
    if response.overview is None:
        return response
    overview = response.overview.model_copy(
        update={
            "ai_answers": len(log.answers),
            "reused_answers": log.reused,
            "reused_from": log.reused_from,
        }
    )
    return response.model_copy(update={"overview": overview})


_RULES_LIMIT = (
    "Rules only report problems the input states in plain words. They can see that "
    "something is mentioned, but not whether it is done well."
)
_FORMAT_NAMES = {
    "mermaid": "Mermaid",
    "plantuml": "PlantUML",
    "graphviz": "Graphviz DOT",
    "arrow": "arrow notation",
}


def _why_no_ai(request: DesignReviewRequest) -> str:
    if config.USE_LLM_REVIEWS:
        return f" because {config.why_ai_failed(request.provider, request.review_depth)}"
    return " because AI review is turned off"


def _label(specialist: str, checks: list[ReviewCheck]) -> list[SpecialistCheck]:
    return [
        SpecialistCheck(specialist=specialist, **check.model_dump()) for check in checks
    ]


def _describe_input(request: DesignReviewRequest) -> str:
    facts = read_diagram_facts(request.diagram_text or "")
    if not facts.components:
        described = "The components in this input could not be listed without an AI model."
    else:
        listed = facts.components[:MAX_LISTED_COMPONENTS]
        extra = len(facts.components) - len(listed)
        names = _join([*listed, f"{extra} more"] if extra else listed)
        described = (
            f"The diagram shows {_count(len(facts.components), 'component')} and "
            f"{_count(facts.connection_count, 'connection')}: {names}."
        )
    context = (request.context or "").strip()
    return f"{described} Context you gave: {context}" if context else described


def _nothing_assessed(overview: ReviewOverview) -> bool:
    return overview.review_method == "none" or (
        bool(overview.checks)
        and all(
            check.result in ("not_assessed", "mentioned") for check in overview.checks
        )
    )


def _conclude(
    findings: list[DesignFinding], checks: Sequence[ReviewCheck] = ()
) -> str:
    unknown = sum(check.result == "not_assessed" for check in checks)
    if checks and not findings and unknown == len(checks):
        return (
            "Nothing could be assessed, because the input does not mention any of these "
            "areas. Adding context may help."
        )
    gap = f" {unknown} of {len(checks)} checks could not be assessed." if unknown else ""
    mentioned = sum(check.result == "mentioned" for check in checks)
    if mentioned:
        gap += (
            f" {_count(mentioned, 'area')} mentioned, but rules cannot tell whether "
            "it is done well."
        )
    if not findings:
        return (
            "None of the checks raised an issue. That does not prove the design is "
            f"sound.{gap}"
        )
    counts = Counter(finding.severity for finding in findings)
    breakdown = _join(
        [f"{counts[level]} {level.lower()}" for level in SEVERITY_ORDER if counts[level]]
    )
    return (
        f"The checks raised {_count(len(findings), 'finding')} ({breakdown}). "
        f"Start with: {sort_findings(findings)[0].issue}{gap}"
    )


def _count(number: int, noun: str) -> str:
    return f"{number} {noun}" if number == 1 else f"{number} {noun}s"


def _join(items: list[str]) -> str:
    if len(items) < 2:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"
