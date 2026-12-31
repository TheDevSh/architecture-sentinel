import logging
from functools import lru_cache

from langchain_anthropic import ChatAnthropic
from langchain_core.prompts import ChatPromptTemplate
from langchain_openai import ChatOpenAI
from pydantic import BaseModel, SecretStr

from app import config
from app.models.design_review import DesignReviewRequest
from app.models.validation import Provider, ReviewDepth

logger = logging.getLogger(__name__)

type ReviewChatModel = ChatOpenAI | ChatAnthropic


# How much a model thinks. A fixed level keeps cost and results steadier, because
# current models reject temperature.
EFFORT_BY_DEPTH: dict[ReviewDepth, str] = {
    "basic": "low",
    "standard": "medium",
    "deep": "medium",
}


def get_chat_model(
    provider: Provider, review_depth: ReviewDepth
) -> ReviewChatModel | None:
    """Return None when AI is off. Raise when it is on but cannot be used."""
    if not config.USE_LLM_REVIEWS:
        return None
    if not config.has_key(provider):
        raise RuntimeError(config.why_ai_failed(provider, review_depth))
    return _build_chat_model(
        provider, config.model_for(provider, review_depth), EFFORT_BY_DEPTH[review_depth]
    )


@lru_cache(maxsize=6)
def _build_chat_model(
    provider: Provider, model_name: str, effort: str
) -> ReviewChatModel:
    if provider == "anthropic":
        return ChatAnthropic(
            model=model_name,
            api_key=SecretStr(config.ANTHROPIC_API_KEY),
            max_tokens=16384,
            reasoning_effort=effort,
        )
    # GPT-4 models take a temperature and reject an effort. Later ones do the opposite.
    settings = (
        {"temperature": 0}
        if model_name.startswith("gpt-4")
        else {"reasoning_effort": effort}
    )
    return ChatOpenAI(
        model=model_name, api_key=SecretStr(config.OPENAI_API_KEY), **settings
    )


def invoke_diagram_prompt[Output: BaseModel](
    request: DesignReviewRequest,
    prompt: ChatPromptTemplate,
    output_schema: type[Output],
) -> Output | None:
    chat_model = get_chat_model(request.provider, request.review_depth)
    if chat_model is None:
        return None

    logger.info(
        "llm: calling model=%s depth=%s task=%s",
        chat_model.model,
        request.review_depth,
        output_schema.__name__,
    )
    if request.provider == "anthropic":
        # Native JSON output avoids forced tool calls, which conflict with thinking.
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
