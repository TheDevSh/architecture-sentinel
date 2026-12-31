from fastapi import HTTPException

from app.models.design_review import (
    DesignReviewRequest,
    ImageReadRequest,
    ImageReadResponse,
)
from app.models.validation import DiagramValidationResult, PreparedReviewInput
from app.services.image_parser import (
    ImageAIError,
    ImageInputError,
    read_architecture_image,
)
from app.validators.pipeline import DiagramValidationPipeline

_pipeline = DiagramValidationPipeline()
# What IMAGE_PARSING_PROMPT asks the model to say.
_NO_DIAGRAM = "no architecture diagram found"


def read_image_or_reject(request: ImageReadRequest) -> ImageReadResponse:
    """Read an image so that the user can check the text before the review."""
    try:
        reading = read_architecture_image(
            request.diagram_image_base64,
            review_depth=request.review_depth,
            provider=request.provider,
        )
    except ImageInputError as exc:
        raise _image_rejected("The diagram image could not be read.", str(exc)) from exc
    except ImageAIError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    if reading.text.strip().lower().startswith(_NO_DIAGRAM):
        raise _image_rejected(
            "No architecture diagram was found in the image.",
            "Upload an image that shows the parts of a system and how they connect.",
        )
    return ImageReadResponse(image_text=reading.text, model=reading.model)


def _image_rejected(message: str, reason: str) -> HTTPException:
    validation = DiagramValidationResult(is_valid=False, score=0, reasons=[reason])
    return HTTPException(
        status_code=422,
        detail={
            "message": message,
            "validation": validation.model_dump(),
            "image_parsed": False,
        },
    )


def prepare_or_reject(request: DesignReviewRequest) -> PreparedReviewInput:
    """
    Parse image (if any), validate the diagram, and reject early when invalid.
    Specialist LLM agents are only called after this succeeds.
    """
    prepared = _pipeline.prepare(request)
    if prepared.ai_error:
        raise HTTPException(status_code=503, detail=prepared.ai_error)
    if not prepared.validation.is_valid:
        if prepared.image_error:
            message = "The diagram image could not be read."
        elif (request.diagram_text or "").strip():
            message = (
                "Input must be a supported architecture diagram in Mermaid, "
                "PlantUML, Graphviz DOT, or arrow notation."
            )
        else:
            message = "Input does not look like a high-level architecture diagram."
        raise HTTPException(
            status_code=422,
            detail={
                "message": message,
                "validation": prepared.validation.model_dump(),
                "image_parsed": prepared.image_parsed,
            },
        )
    return prepared


def to_agent_request(prepared: PreparedReviewInput) -> DesignReviewRequest:
    return DesignReviewRequest(
        diagram_text=prepared.diagram_text,
        context=prepared.context,
        review_depth=prepared.review_depth,
        provider=prepared.provider,
    )
