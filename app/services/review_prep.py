from fastapi import HTTPException

from app.models.design_review import DesignReviewRequest
from app.models.validation import PreparedReviewInput
from app.validators.pipeline import DiagramValidationPipeline

_pipeline = DiagramValidationPipeline()


def prepare_or_reject(request: DesignReviewRequest) -> PreparedReviewInput:
    """
    Parse image (if any), validate the diagram, and reject early when invalid.
    Specialist LLM agents are only called after this succeeds.
    """
    prepared = _pipeline.prepare(request)
    if not prepared.validation.is_valid:
        if (request.diagram_text or "").strip():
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
        use_llm_validator=False,
    )
