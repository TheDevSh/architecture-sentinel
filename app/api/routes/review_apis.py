from fastapi import APIRouter

from app import config
from app.agents.cost_agent import CostAgent
from app.agents.design_agent import DesignAgent
from app.agents.orchestrator import ReviewOrchestrator
from app.agents.overview import with_preparation, with_reuse
from app.agents.security_agent import SecurityAgent
from app.models.design_review import (
    ArchitectureReviewResponse,
    DesignReviewRequest,
    DesignReviewResponse,
    ImageReadRequest,
    ImageReadResponse,
    ProviderOption,
    ReviewOptions,
)
from app.services.answer_cache import track_answers
from app.services.review_prep import (
    prepare_or_reject,
    read_image_or_reject,
    to_agent_request,
)

design_agent = DesignAgent()
cost_agent = CostAgent()
security_agent = SecurityAgent()
orchestrator = ReviewOrchestrator()
router = APIRouter(prefix="/api/v1/reviews", tags=["Design Review"])


@router.get("/")
def test():
    return {"message": "Design review works"}


@router.get("/options", response_model=ReviewOptions)
def review_options() -> ReviewOptions:
    """Say which AI providers and models a review can use. Never returns keys."""
    return ReviewOptions(
        ai_on=config.USE_LLM_REVIEWS,
        providers=[
            ProviderOption(
                id=provider,
                name=config.PROVIDER_NAMES[provider],
                models=config.MODELS[provider],
            )
            for provider in config.usable_providers()
        ],
    )


@router.post("/read-image", response_model=ImageReadResponse)
def read_image(request: ImageReadRequest):
    """Read a diagram image without reviewing it, so the user can correct the text."""
    with track_answers(request.fresh) as log:
        response = read_image_or_reject(request)
    return response.model_copy(update={"reused_from": log.reused_from})


@router.post("/design", response_model=DesignReviewResponse)
def review_design(request: DesignReviewRequest):
    return _review_with(design_agent, request)


@router.post("/cost", response_model=DesignReviewResponse)
def review_cost(request: DesignReviewRequest):
    return _review_with(cost_agent, request)


@router.post("/security", response_model=DesignReviewResponse)
def review_security(request: DesignReviewRequest):
    return _review_with(security_agent, request)


@router.post("/full", response_model=ArchitectureReviewResponse)
def review_architecture(request: DesignReviewRequest):
    with track_answers(request.fresh) as log:
        prepared = prepare_or_reject(request)
        response = orchestrator.review(to_agent_request(prepared), prepared=prepared)
    return with_reuse(response, log)


def _review_with(
    agent: DesignAgent | CostAgent | SecurityAgent, request: DesignReviewRequest
) -> DesignReviewResponse:
    with track_answers(request.fresh) as log:
        prepared = prepare_or_reject(request)
        response = agent.review(to_agent_request(prepared))
    return with_reuse(with_preparation(response, prepared), log)
