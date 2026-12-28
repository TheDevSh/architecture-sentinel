import logging

from app.agents.scoring import score_from_findings
from app.models.design_agent_review import DesignAgentLLMOutput
from app.models.design_review import (
    DesignFinding,
    DesignReviewRequest,
    DesignReviewResponse,
)
from app.prompts.design_review import DESIGN_REVIEW_PROMPT
from app.services.llm import invoke_diagram_prompt

logger = logging.getLogger(__name__)


class DesignAgent:
    def review(self, request: DesignReviewRequest) -> DesignReviewResponse:
        try:
            response = self._llm_review(request)
            if response is not None:
                return response
        except Exception as exc:
            logger.warning("design-agent: LLM failed (%s), using rules", type(exc).__name__)
        else:
            logger.info("design-agent: LLM unavailable, using rules")
        return self._rule_based_review(request)

    def _llm_review(self, request: DesignReviewRequest) -> DesignReviewResponse | None:
        result = invoke_diagram_prompt(
            request, DESIGN_REVIEW_PROMPT, DesignAgentLLMOutput
        )
        if result is None:
            return None

        findings = result.findings
        score = score_from_findings(findings)
        logger.info(
            "design-agent: LLM review completed with %s finding(s)", len(findings)
        )

        return DesignReviewResponse(
            agent="design-agent",
            score=score,
            summary=f"LLM design review: {result.summary}",
            findings=findings,
            recommendations=[finding.recommendation for finding in findings],
        )

    def _rule_based_review(self, request: DesignReviewRequest) -> DesignReviewResponse:
        findings: list[DesignFinding] = []
        diagram = (request.diagram_text or "").lower()

        if "database" in diagram and diagram.count("database") == 1:
            findings.append(
                DesignFinding(
                    severity="HIGH",
                    category="Availability",
                    issue="Architecture appears to rely on a single database.",
                    impact="Database failure may impact the entire system.",
                    recommendation="Consider replicas, failover, backups, and service-owned data boundaries.",
                )
            )

        if "queue" not in diagram and "kafka" not in diagram:
            findings.append(
                DesignFinding(
                    severity="MEDIUM",
                    category="Scalability",
                    issue="No asynchronous processing component is visible.",
                    impact="Traffic spikes may directly overload downstream services.",
                    recommendation="Consider queues or event streaming for heavy or retryable workflows.",
                )
            )

        score = score_from_findings(findings)
        logger.info(
            "design-agent: rule-based review completed with %s finding(s)",
            len(findings),
        )

        return DesignReviewResponse(
            agent="design-agent",
            score=score,
            summary=f"Rule-based design review found {len(findings)} issue(s).",
            findings=findings,
            recommendations=[finding.recommendation for finding in findings],
        )
