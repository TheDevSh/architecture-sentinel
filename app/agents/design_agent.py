import logging

from app.agents.keyword_rules import (
    ASYNC,
    DATABASE,
    DATABASE_COPY,
    DATABASE_COPY_ABSENT,
    DATABASE_SINGLE,
    PEOPLE_WAIT,
    review_with_rules,
    KeywordRule,
)
from app.agents.overview import llm_overview, not_assessed
from app.agents.scoring import score_from_findings
from app.models.design_agent_review import DesignAgentLLMOutput
from app.models.design_review import (
    DesignFinding,
    DesignReviewRequest,
    DesignReviewResponse,
)
from app.prompts.design_review import DESIGN_REVIEW_PROMPT
from app.services.llm import invoke_diagram_prompt
from app.services.standards import keep_known_standards

logger = logging.getLogger(__name__)

RULES = (
    KeywordRule(
        area="Database redundancy",
        looked_for="Whether the database has a second copy.",
        applies_to=DATABASE,
        present=DATABASE_COPY,
        absent=DATABASE_COPY_ABSENT,
        problem=DATABASE_SINGLE,
        finding=DesignFinding(
            severity="HIGH",
            category="Availability",
            issue="The input describes a single database instance or no standby.",
            impact="Losing the database stops everything that depends on it.",
            recommendation="Add a standby with automatic failover.",
            standards=["DES-08"],
        ),
    ),
    KeywordRule(
        area="Waiting for slow work",
        looked_for="A queue or events for work that does not need an immediate answer.",
        present=ASYNC,
        problem=PEOPLE_WAIT,
        present_wins=True,
        finding=DesignFinding(
            severity="MEDIUM",
            category="Scalability",
            issue="The input says people wait for work to finish, and no queue or events are shown.",
            impact="A slow step holds up everything that waits for it.",
            recommendation="Move work that can finish later behind a queue or events.",
            standards=["DES-06"],
        ),
    ),
)


class DesignAgent:
    def review(self, request: DesignReviewRequest) -> DesignReviewResponse:
        try:
            response = self._llm_review(request)
            if response is not None:
                return response
        except Exception as exc:
            logger.warning("design-agent: LLM failed (%s), not assessed", type(exc).__name__)
            return not_assessed("design", request)
        logger.info("design-agent: LLM off, using rules")
        return self._rule_based_review(request)

    def _llm_review(self, request: DesignReviewRequest) -> DesignReviewResponse | None:
        result = invoke_diagram_prompt(
            request, DESIGN_REVIEW_PROMPT, DesignAgentLLMOutput
        )
        if result is None:
            return None

        findings = keep_known_standards("design", result.findings)
        score = score_from_findings(findings)
        logger.info(
            "design-agent: LLM review completed with %s finding(s)", len(findings)
        )

        return DesignReviewResponse(
            agent="design-agent",
            score=score,
            summary=f"LLM design review: {result.summary}",
            overview=llm_overview("design", request, result, findings),
            findings=findings,
            recommendations=[finding.recommendation for finding in findings],
        )

    def _rule_based_review(self, request: DesignReviewRequest) -> DesignReviewResponse:
        return review_with_rules("design", request, RULES)
