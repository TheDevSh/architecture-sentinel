import logging
from functools import lru_cache
from typing import Literal

from langchain_anthropic import ChatAnthropic
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, SecretStr

from app import config
from app.models.design_review import DesignReviewRequest
from app.models.validation import ReviewDepth

logger = logging.getLogger(__name__)

type ReviewChatModel = ChatOpenAI | ChatAnthropic


def get_chat_model(review_depth: ReviewDepth) -> ReviewChatModel | None:
    if not config.llm_enabled(review_depth):
        return None

    if review_depth == "deep":
        return _build_chat_model("anthropic", config.ANTHROPIC_MODEL_DEEP)
    return _build_chat_model("openai", config.OPENAI_MODELS_BY_DEPTH[review_depth])


@lru_cache(maxsize=3)
def _build_chat_model(
    provider: Literal["openai", "anthropic"], model_name: str
) -> ReviewChatModel:
    if provider == "anthropic":
        # Current Opus models reject non-default sampling parameters.
        return ChatAnthropic(
            model=model_name,
            api_key=SecretStr(config.ANTHROPIC_API_KEY),
            max_tokens=16384,
        )
    return ChatOpenAI(
        model=model_name,
        temperature=0,
        api_key=SecretStr(config.OPENAI_API_KEY),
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
        chat_model.model,
        request.review_depth,
        output_schema.__name__,
    )
    if request.review_depth == "deep":
        # Native JSON output avoids forced tool calls with Opus's adaptive thinking.
        structured_model = chat_model.with_structured_output(
            output_schema, method="json_schema"
        )
    else:
        structured_model = chat_model.with_structured_output(output_schema)
    chain = prompt | structured_model
    result = chain.invoke(
        {
            "diagram_text": request.diagram_text or "",
            "context": request.context or "No additional context provided.",
        }
    )
    if not isinstance(result, output_schema):
        raise ValueError(f"Expected structured output: {output_schema.__name__}")
    return result
