import logging

from app.agents.keyword_rules import (
    DATABASE,
    DATABASE_COPY,
    DATABASE_COPY_ABSENT,
    DATABASE_SINGLE,
    KeywordRule,
    review_with_rules,
)
from app.agents.overview import llm_overview, not_assessed
from app.agents.scoring import score_from_findings
from app.models.availability_agent_review import AvailabilityAgentLLMOutput
from app.models.design_review import (
    DesignFinding,
    DesignReviewRequest,
    DesignReviewResponse,
)
from app.prompts.availability_review import AVAILABILITY_REVIEW_PROMPT
from app.services.llm import invoke_diagram_prompt
from app.services.standards import keep_known_standards

logger = logging.getLogger(__name__)

RULES = (
    KeywordRule(
        area="Load balancing",
        looked_for="Something that spreads traffic, including managed entry points.",
        present=(
            r"\bload[- ]?balanc\w*|\bbalances? (?:the )?load\b|\b[an]lb\b|\belb\b|\bhaproxy\b|"
            r"\bnginx\b|\benvoy\b|\btraefik\b|\bf5\b|\bingress\b|\bapi gateway\b|"
            r"\bapplication gateway\b|\bfront door\b|\bcdn\b|\bcloudfront\b|\bcloudflare\b|"
            r"\bserverless\b|\blambda\b|\bcloud run\b|\bservice mesh\b"
        ),
        absent=r"\bload ?balanc(?:ers?|ing)\b",
        finding=DesignFinding(
            severity="HIGH",
            category="Availability",
            issue="The input says there is no load balancer.",
            impact="Traffic keeps going to an instance that has failed.",
            recommendation="Put a load balancer in front of at least two instances.",
            standards=["AVL-02"],
        ),
    ),
    KeywordRule(
        area="Database failover",
        looked_for="A replica or standby for the database.",
        applies_to=DATABASE,
        present=DATABASE_COPY,
        absent=DATABASE_COPY_ABSENT,
        problem=DATABASE_SINGLE,
        finding=DesignFinding(
            severity="HIGH",
            category="Availability",
            issue="The input describes a single database instance or no failover.",
            impact="The database stays down until someone repairs or restores it.",
            recommendation="Add a standby with automatic failover, and test it.",
            standards=["AVL-03"],
        ),
    ),
    KeywordRule(
        area="Region or site loss",
        looked_for="A second region or site, or a disaster recovery setup.",
        present=(
            r"\bmulti[- ]?region\b|\b(?:second|secondary|other|both|either|two) (?:regions?|sites?)\b|"
            r"\bcross[- ]region\b|\bactive[-/ ](?:active|passive)\b|\bdisaster recovery\b"
        ),
        problem=(
            r"\b(?:single|(?:in|to|from) (?:just )?one) "
            r"(?:region|site|server room|data ?cent(?:er|re))\b"
        ),
        present_wins=True,
        finding=DesignFinding(
            severity="MEDIUM",
            category="Availability",
            issue="The input says everything runs in a single region or site.",
            impact="Losing that location stops the whole system.",
            recommendation="Decide how long an outage is acceptable, and plan recovery elsewhere if needed.",
            standards=["AVL-05"],
        ),
    ),
)


class AvailabilityAgent:
    def review(self, request: DesignReviewRequest) -> DesignReviewResponse:
        try:
            response = self._llm_review(request)
            if response is not None:
                return response
        except Exception as exc:
            logger.warning("availability-agent: LLM failed (%s), not assessed", type(exc).__name__)
            return not_assessed("availability", request)
        logger.info("availability-agent: LLM off, using rules")
        return self._rule_based_review(request)

    def _llm_review(self, request: DesignReviewRequest) -> DesignReviewResponse | None:
        result = invoke_diagram_prompt(
            request, AVAILABILITY_REVIEW_PROMPT, AvailabilityAgentLLMOutput
        )
        if result is None:
            return None

        findings = keep_known_standards("availability", result.findings)
        score = score_from_findings(findings)
        logger.info(
            "availability-agent: LLM review completed with %s finding(s)",
            len(findings),
        )

        return DesignReviewResponse(
            agent="availability-agent",
            score=score,
            summary=f"LLM availability review: {result.summary}",
            overview=llm_overview("availability", request, result, findings),
            findings=findings,
            recommendations=[finding.recommendation for finding in findings],
        )

    def _rule_based_review(self, request: DesignReviewRequest) -> DesignReviewResponse:
        return review_with_rules("availability", request, RULES)
