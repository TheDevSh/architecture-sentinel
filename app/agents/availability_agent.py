import logging

from app.agents.scoring import score_from_findings
from app.models.availability_agent_review import AvailabilityAgentLLMOutput
from app.models.design_review import (
    DesignFinding,
    DesignReviewRequest,
    DesignReviewResponse,
)
from app.prompts.availability_review import AVAILABILITY_REVIEW_PROMPT
from app.services.llm import invoke_diagram_prompt

logger = logging.getLogger(__name__)


class AvailabilityAgent:
    def review(self, request: DesignReviewRequest) -> DesignReviewResponse:
        try:
            response = self._llm_review(request)
            if response is not None:
                return response
        except Exception as exc:
            logger.warning(
                "availability-agent: LLM failed (%s), using rules", type(exc).__name__
            )
        else:
            logger.info("availability-agent: LLM unavailable, using rules")
        return self._rule_based_review(request)

    def _llm_review(self, request: DesignReviewRequest) -> DesignReviewResponse | None:
        result = invoke_diagram_prompt(
            request, AVAILABILITY_REVIEW_PROMPT, AvailabilityAgentLLMOutput
        )
        if result is None:
            return None

        findings = result.findings
        score = score_from_findings(findings)
        logger.info(
            "availability-agent: LLM review completed with %s finding(s)",
            len(findings),
        )

        return DesignReviewResponse(
            agent="availability-agent",
            score=score,
            summary=f"LLM availability review: {result.summary}",
            findings=findings,
            recommendations=[finding.recommendation for finding in findings],
        )

    def _rule_based_review(self, request: DesignReviewRequest) -> DesignReviewResponse:
        findings: list[DesignFinding] = []
        diagram = (request.diagram_text or "").lower()

        lb_keywords = ("load balancer", "load-balancer", "alb", "nlb", "elb")
        if not any(keyword in diagram for keyword in lb_keywords):
            findings.append(
                DesignFinding(
                    severity="HIGH",
                    category="Availability",
                    issue="No load balancer is described.",
                    impact="A single instance failure can take the service offline.",
                    recommendation="Front stateless services with a load balancer and multiple instances.",
                )
            )

        if "database" in diagram and "replica" not in diagram and "failover" not in diagram:
            findings.append(
                DesignFinding(
                    severity="HIGH",
                    category="Availability",
                    issue="Database high availability is not described.",
                    impact="Primary database failure may cause extended downtime.",
                    recommendation="Add replicas, automated failover, and tested backup restore.",
                )
            )

        region_keywords = ("multi-region", "multi region", "active-active", "active/passive")
        if not any(keyword in diagram for keyword in region_keywords):
            findings.append(
                DesignFinding(
                    severity="MEDIUM",
                    category="Availability",
                    issue="No multi-region or disaster recovery topology is visible.",
                    impact="Regional outages may be hard to recover from quickly.",
                    recommendation="Document RTO/RPO targets and add cross-region failover where needed.",
                )
            )

        score = score_from_findings(findings)
        logger.info(
            "availability-agent: rule-based review completed with %s finding(s)",
            len(findings),
        )

        return DesignReviewResponse(
            agent="availability-agent",
            score=score,
            summary=f"Rule-based availability review found {len(findings)} issue(s).",
            findings=findings,
            recommendations=[finding.recommendation for finding in findings],
        )
