import logging
from functools import lru_cache

from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from pydantic import BaseModel

from app.config import OPENAI_API_KEY, OPENAI_MODELS_BY_DEPTH, llm_enabled
from app.models.design_review import DesignReviewRequest
from app.models.validation import ReviewDepth

logger = logging.getLogger(__name__)


def get_chat_model(review_depth: ReviewDepth) -> ChatOpenAI | None:
    if not llm_enabled():
        return None

    return _build_chat_model(OPENAI_MODELS_BY_DEPTH[review_depth])


@lru_cache(maxsize=3)
def _build_chat_model(model_name: str) -> ChatOpenAI:
    return ChatOpenAI(
        model=model_name,
        temperature=0,
        api_key=OPENAI_API_KEY,
    )


def invoke_diagram_prompt[Output: BaseModel](
    request: DesignReviewRequest,
    prompt: ChatPromptTemplate,
    output_schema: type[Output],
) -> Output | None:
    chat_model = get_chat_model(request.review_depth)
    if chat_model is None:
        return None

    logger.info(
        "llm: calling model=%s depth=%s task=%s",
        chat_model.model_name,
        request.review_depth,
        output_schema.__name__,
    )
    chain = prompt | chat_model.with_structured_output(output_schema)
    result = chain.invoke(
        {
            "diagram_text": request.diagram_text or "",
            "context": request.context or "No additional context provided.",
        }
    )
    if not isinstance(result, output_schema):
        raise ValueError(f"Expected structured output: {output_schema.__name__}")
    return result
