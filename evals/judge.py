"""Optional LLM judge: is each finding supported by the diagram or context?"""

import logging

from langchain_core.prompts import ChatPromptTemplate
from pydantic import BaseModel

from app.models.design_review import DesignFinding, DesignReviewRequest
from app.models.validation import Provider, ReviewDepth
from app.services.llm import invoke_diagram_prompt
from evals.models import JudgedFinding, ReviewInput, Verdict

logger = logging.getLogger(__name__)

JUDGE_PROMPT = ChatPromptTemplate.from_messages(
    [
        (
            "system",
            """You audit findings that an automated reviewer wrote about a system architecture.
Judge only whether each finding is supported by the diagram and context. Do not
judge whether it is important, well written, or generally good advice.

Give each finding exactly one verdict:
- grounded: the diagram or context states or shows the problem, or it follows
  directly from what is shown.
- omission: the finding says something is missing or unspecified, and the input
  is indeed silent about it.
- unsupported: the finding asserts a fact about this system that the input does
  not state or show, such as an instance count, zone, or traffic pattern.
- contradicted: the input says or shows the opposite, including when it already
  provides what the finding calls missing. Recognize products by function, for
  example Keycloak provides authentication.

Hedging words such as "potential" do not make an invented fact supported.
Judge the issue first; use the impact only to clarify what the issue means.
Return one verdict per finding, using its number, with a one-sentence reason
that cites the relevant part of the input.""",
        ),
        (
            "human",
            """Diagram:
{diagram_text}

Context:
{context}

Findings:
{findings}""",
        ),
    ]
)


class FindingVerdict(BaseModel):
    finding_number: int
    reason: str
    verdict: Verdict


class JudgeOutput(BaseModel):
    verdicts: list[FindingVerdict]


JUDGE_DEPTH: ReviewDepth = "standard"


def judge_provider_for(provider: Provider) -> Provider:
    """Pick the other provider so no model grades its own findings."""
    return "openai" if provider == "anthropic" else "anthropic"


def judge_findings(
    case: ReviewInput, findings: list[DesignFinding], judge_provider: Provider
) -> list[JudgedFinding] | None:
    """Return one verdict per finding, or None if the judge failed."""
    if not findings:
        return []

    numbered = "\n".join(
        f"{number}. Issue: {finding.issue}\n   Impact: {finding.impact}"
        for number, finding in enumerate(findings, start=1)
    )
    request = DesignReviewRequest(
        diagram_text=case.diagram_text,
        context=case.context,
        review_depth=JUDGE_DEPTH,
        provider=judge_provider,
    )
    try:
        output = invoke_diagram_prompt(
            request, JUDGE_PROMPT.partial(findings=numbered), JudgeOutput
        )
    except Exception as exc:
        logger.warning("judge: failed on %s (%s)", case.id, type(exc).__name__)
        return None

    verdicts = sorted(output.verdicts, key=lambda v: v.finding_number) if output else []
    if [v.finding_number for v in verdicts] != list(range(1, len(findings) + 1)):
        logger.warning("judge: verdicts did not match the findings on %s", case.id)
        return None
    return [
        JudgedFinding(issue=finding.issue, verdict=v.verdict, reason=v.reason)
        for finding, v in zip(findings, verdicts, strict=True)
    ]
