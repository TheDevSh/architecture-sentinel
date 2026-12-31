import logging

from app.agents.overview import llm_overview, not_assessed
from app.agents.scoring import score_from_findings
from app.models.cost_agent_review import CostAgentLLMOutput
from app.models.design_review import DesignReviewRequest, DesignReviewResponse
from app.prompts.cost_review import COST_REVIEW_PROMPT
from app.services.llm import invoke_diagram_prompt
from app.services.standards import keep_known_standards

logger = logging.getLogger(__name__)


class CostAgent:
    def review(self, request: DesignReviewRequest) -> DesignReviewResponse:
        try:
            response = self._llm_review(request)
            if response is not None:
                return response
        except Exception as exc:
            logger.warning("cost-agent: LLM failed (%s), not assessed", type(exc).__name__)
            return not_assessed("cost", request)
        logger.info("cost-agent: LLM off, cost not assessed")
        return not_assessed("cost", request)

    def _llm_review(self, request: DesignReviewRequest) -> DesignReviewResponse | None:
        result = invoke_diagram_prompt(
            request, COST_REVIEW_PROMPT, CostAgentLLMOutput
        )
        if result is None:
            return None

        findings = keep_known_standards("cost", result.findings)
        score = score_from_findings(findings)
        logger.info(
            "cost-agent: LLM review completed with %s finding(s)", len(findings)
        )

        return DesignReviewResponse(
            agent="cost-agent",
            score=score,
            summary=f"LLM cost review: {result.summary}",
            overview=llm_overview("cost", request, result, findings),
            findings=findings,
            recommendations=[finding.recommendation for finding in findings],
        )
