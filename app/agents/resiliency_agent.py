import logging

from app.agents.keyword_rules import (
    ASYNC,
    PEOPLE_WAIT,
    review_with_rules,
    KeywordRule,
)
from app.agents.overview import llm_overview, not_assessed
from app.agents.scoring import score_from_findings
from app.models.design_review import (
    DesignFinding,
    DesignReviewRequest,
    DesignReviewResponse,
)
from app.models.resiliency_agent_review import ResiliencyAgentLLMOutput
from app.prompts.resiliency_review import RESILIENCY_REVIEW_PROMPT
from app.services.llm import invoke_diagram_prompt
from app.services.standards import keep_known_standards

logger = logging.getLogger(__name__)

RULES = (
    KeywordRule(
        area="Fault isolation",
        looked_for="Timeouts, retries, circuit breakers, bulkheads, or fallbacks.",
        present=(
            r"\btime[- ]?outs?\b|\bretr(?:y|ies|ied)\b|\bcircuit[- ]breakers?\b|\bbulkheads?\b|"
            r"\bfallbacks?\b|\bback[- ]?off\b"
        ),
        absent=r"\b(?:time ?outs?|retr(?:y|ies)|circuit breakers?|fault isolation)\b",
        finding=DesignFinding(
            severity="MEDIUM",
            category="Resiliency",
            issue="The input says some calls have no timeout, retry, or circuit breaker.",
            impact="One slow dependency can hold up everything that calls it.",
            recommendation="Add timeouts first, then limited retries with backoff.",
            standards=["RES-01"],
        ),
    ),
    KeywordRule(
        area="Waiting for slow work",
        looked_for="Queues or events that keep users from waiting on slow work.",
        present=ASYNC,
        problem=PEOPLE_WAIT,
        present_wins=True,
        finding=DesignFinding(
            severity="MEDIUM",
            category="Resiliency",
            issue="The input says people wait for work to finish, and no queue or events are shown.",
            impact="A slow or failing step can block the whole request.",
            recommendation="Move work that can finish later behind a queue or events.",
            standards=["RES-02"],
        ),
    ),
    KeywordRule(
        area="Health checks",
        looked_for="Readiness, liveness, or other health checks.",
        present=r"\bhealth[- ]?(?:checks?|endpoints?|probes?)\b|\breadiness\b|\bliveness\b|\bprobes?\b",
        absent=r"\b(?:health ?(?:checks?|probes?)|probes?)\b",
        finding=DesignFinding(
            severity="LOW",
            category="Resiliency",
            issue="The input says there are no health checks.",
            impact="Failed instances may keep receiving traffic.",
            recommendation="Add health checks and connect them to whatever routes traffic.",
            standards=["RES-06"],
        ),
    ),
)


class ResiliencyAgent:
    def review(self, request: DesignReviewRequest) -> DesignReviewResponse:
        try:
            response = self._llm_review(request)
            if response is not None:
                return response
        except Exception as exc:
            logger.warning("resiliency-agent: LLM failed (%s), not assessed", type(exc).__name__)
            return not_assessed("resiliency", request)
        logger.info("resiliency-agent: LLM off, using rules")
        return self._rule_based_review(request)

    def _llm_review(self, request: DesignReviewRequest) -> DesignReviewResponse | None:
        result = invoke_diagram_prompt(
            request, RESILIENCY_REVIEW_PROMPT, ResiliencyAgentLLMOutput
        )
        if result is None:
            return None

        findings = keep_known_standards("resiliency", result.findings)
        score = score_from_findings(findings)
        logger.info(
            "resiliency-agent: LLM review completed with %s finding(s)",
            len(findings),
        )

        return DesignReviewResponse(
            agent="resiliency-agent",
            score=score,
            summary=f"LLM resiliency review: {result.summary}",
            overview=llm_overview("resiliency", request, result, findings),
            findings=findings,
            recommendations=[finding.recommendation for finding in findings],
        )

    def _rule_based_review(self, request: DesignReviewRequest) -> DesignReviewResponse:
        return review_with_rules("resiliency", request, RULES)
