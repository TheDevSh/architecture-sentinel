import logging

from app import config
from app.models.design_review import DesignReviewRequest
from app.models.validation import DiagramValidationResult, PreparedReviewInput
from app.services.image_parser import (
    ImageAIError,
    ImageInputError,
    parse_architecture_image,
)
from app.validators.formats import check_diagram_format
from app.validators.llm_validator import LLMDiagramValidator
from app.validators.rule_based import RuleBasedDiagramValidator

logger = logging.getLogger(__name__)


class DiagramValidationPipeline:
    """
    Prepare review input:
    1. Restrict pasted diagram_text to a supported format
    2. Parse image to text when needed
    3. Decide whether it is an architecture: the LLM when AI is on, otherwise rules
    """

    def __init__(self) -> None:
        self._rule_validator = RuleBasedDiagramValidator()
        self._llm_validator = LLMDiagramValidator()

    def prepare(self, request: DesignReviewRequest) -> PreparedReviewInput:
        image_parsed = False
        user_text = (request.diagram_text or "").strip()
        diagram_text = user_text

        if user_text:
            format_gate = check_diagram_format(user_text)
            user_text = format_gate.normalized_text or user_text
            diagram_text = user_text
            if not format_gate.is_valid:
                logger.info(
                    "validation-pipeline: diagram format rejected; "
                    "skipping image parse, validation, and specialist agents"
                )
                return PreparedReviewInput(
                    diagram_text=user_text,
                    context=request.context,
                    review_depth=request.review_depth,
                    provider=request.provider,
                    validation=DiagramValidationResult(
                        is_valid=False,
                        score=0,
                        reasons=format_gate.reasons,
                        validator="pipeline",
                        diagram_text=user_text,
                        detected_format=format_gate.detected_format,
                    ),
                    image_parsed=False,
                )

        image_text = (request.image_text or "").strip()
        if request.diagram_image_base64 and not image_text:
            logger.info("validation-pipeline: parsing architecture image")
            try:
                image_text = parse_architecture_image(
                    request.diagram_image_base64,
                    review_depth=request.review_depth,
                    provider=request.provider,
                )
            except (ImageInputError, ImageAIError) as exc:
                logger.info("validation-pipeline: image not read; skipping review")
                return PreparedReviewInput(
                    diagram_text=user_text,
                    context=request.context,
                    review_depth=request.review_depth,
                    provider=request.provider,
                    validation=DiagramValidationResult(
                        is_valid=False, score=0, reasons=[str(exc)], validator="pipeline"
                    ),
                    image_error=str(exc),
                    ai_error=str(exc) if isinstance(exc, ImageAIError) else None,
                )

        if image_text:
            image_parsed = True
            if diagram_text:
                diagram_text = f"{diagram_text}\n\n[From image]\n{image_text}"
            else:
                diagram_text = image_text

        prepared_request = request.model_copy(
            update={"diagram_text": diagram_text, "diagram_image_base64": None, "image_text": None}
        )

        ai_error: str | None = None
        if config.USE_LLM_REVIEWS:
            # AI decides alone. A failed call is an error, not a reason to use rules.
            result = self._llm_validator.validate(prepared_request)
            if result is None:
                why = config.why_ai_failed(request.provider, request.review_depth)
                ai_error = (
                    f"AI could not check this diagram because {why}. "
                    "Try again, or choose another AI provider or depth."
                )
                result = DiagramValidationResult(
                    is_valid=False, score=0, reasons=[ai_error]
                )
            detected_format = (
                check_diagram_format(user_text).detected_format if user_text else "image"
            )
        else:
            result = self._rule_validator.validate(
                prepared_request,
                format_source=user_text or None,
                require_format=bool(user_text),
                image_text=image_text or None,
            )
            detected_format = result.detected_format

        validation = result.model_copy(
            update={
                "validator": "pipeline",
                "diagram_text": diagram_text,
                "detected_format": detected_format,
            }
        )
        logger.info(
            "validation-pipeline: is_valid=%s score=%s image_parsed=%s",
            validation.is_valid,
            validation.score,
            image_parsed,
        )

        return PreparedReviewInput(
            diagram_text=diagram_text,
            context=(request.context or "").strip() or None,
            review_depth=request.review_depth,
            provider=request.provider,
            validation=validation,
            image_parsed=image_parsed,
            ai_error=ai_error,
            image_text_checked=bool((request.image_text or "").strip()),
        )
