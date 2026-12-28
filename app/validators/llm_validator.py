import logging

from app.models.design_review import DesignReviewRequest
from app.models.validation import DiagramValidationLLMOutput, DiagramValidationResult
from app.prompts.diagram_validation import DIAGRAM_VALIDATION_PROMPT
from app.services.llm import invoke_diagram_prompt

logger = logging.getLogger(__name__)


class LLMDiagramValidator:
    """Optional LLM check that the input is a high-level architecture diagram."""

    def validate(self, request: DesignReviewRequest) -> DiagramValidationResult | None:
        try:
            result = invoke_diagram_prompt(
                request, DIAGRAM_VALIDATION_PROMPT, DiagramValidationLLMOutput
            )
        except Exception as exc:
            logger.warning(
                "llm-validator: failed (%s), keeping rule-based result",
                type(exc).__name__,
            )
            return None

        if result is None:
            return None
        validation = DiagramValidationResult(
            is_valid=result.is_valid,
            score=result.score,
            reasons=result.reasons or [result.summary],
            validator="llm",
            diagram_text=request.diagram_text,
        )
        logger.info(
            "llm-validator: is_valid=%s score=%s",
            validation.is_valid,
            validation.score,
        )
        return validation
