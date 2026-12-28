import logging

from app.agents.scoring import score_from_findings
from app.models.design_review import (
    DesignFinding,
    DesignReviewRequest,
    DesignReviewResponse,
)
from app.models.resiliency_agent_review import ResiliencyAgentLLMOutput
from app.prompts.resiliency_review import RESILIENCY_REVIEW_PROMPT
from app.services.llm import invoke_diagram_prompt

logger = logging.getLogger(__name__)


class ResiliencyAgent:
    def review(self, request: DesignReviewRequest) -> DesignReviewResponse:
        try:
            response = self._llm_review(request)
            if response is not None:
                return response
        except Exception as exc:
            logger.warning(
                "resiliency-agent: LLM failed (%s), using rules", type(exc).__name__
            )
        else:
            logger.info("resiliency-agent: LLM unavailable, using rules")
        return self._rule_based_review(request)

    def _llm_review(self, request: DesignReviewRequest) -> DesignReviewResponse | None:
        result = invoke_diagram_prompt(
            request, RESILIENCY_REVIEW_PROMPT, ResiliencyAgentLLMOutput
        )
        if result is None:
            return None

        findings = result.findings
        score = score_from_findings(findings)
        logger.info(
            "resiliency-agent: LLM review completed with %s finding(s)",
            len(findings),
        )

        return DesignReviewResponse(
            agent="resiliency-agent",
            score=score,
            summary=f"LLM resiliency review: {result.summary}",
            findings=findings,
            recommendations=[finding.recommendation for finding in findings],
        )

    def _rule_based_review(self, request: DesignReviewRequest) -> DesignReviewResponse:
        findings: list[DesignFinding] = []
        diagram = (request.diagram_text or "").lower()

        resilience_keywords = (
            "circuit breaker",
            "circuit-breaker",
            "retry",
            "timeout",
            "bulkhead",
            "fallback",
        )
        if not any(keyword in diagram for keyword in resilience_keywords):
            findings.append(
                DesignFinding(
                    severity="MEDIUM",
                    category="Resiliency",
                    issue="No fault-isolation patterns are described.",
                    impact="Downstream failures may cascade across services.",
                    recommendation="Add retries with backoff, timeouts, and circuit breakers.",
                )
            )

        async_keywords = ("queue", "kafka", "pubsub", "event", "stream")
        if not any(keyword in diagram for keyword in async_keywords):
            findings.append(
                DesignFinding(
                    severity="MEDIUM",
                    category="Resiliency",
                    issue="Critical workflows appear fully synchronous.",
                    impact="Slow or failing dependencies can block user-facing requests.",
                    recommendation="Decouple long-running work with queues or event streams.",
                )
            )

        health_keywords = ("health check", "health-check", "readiness", "liveness")
        if not any(keyword in diagram for keyword in health_keywords):
            findings.append(
                DesignFinding(
                    severity="LOW",
                    category="Resiliency",
                    issue="Health checks are not mentioned.",
                    impact="Unhealthy instances may keep receiving traffic.",
                    recommendation="Expose readiness/liveness probes and wire them to the orchestrator.",
                )
            )

        score = score_from_findings(findings)
        logger.info(
            "resiliency-agent: rule-based review completed with %s finding(s)",
            len(findings),
        )

        return DesignReviewResponse(
            agent="resiliency-agent",
            score=score,
            summary=f"Rule-based resiliency review found {len(findings)} issue(s).",
            findings=findings,
            recommendations=[finding.recommendation for finding in findings],
        )
