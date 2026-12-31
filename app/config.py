import os

from dotenv import load_dotenv

from app.models.validation import Provider, ReviewDepth

load_dotenv()

USE_LLM_REVIEWS = os.getenv("USE_LLM_REVIEWS", "false").lower() in {
    "1",
    "true",
    "yes",
}
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
PROVIDER_NAMES: dict[Provider, str] = {"openai": "OpenAI", "anthropic": "Claude"}
# Each can be replaced in .env, for example with OPENAI_MODEL_BASIC.
DEFAULT_MODELS: dict[Provider, dict[ReviewDepth, str]] = {
    "openai": {
        "basic": "gpt-6-luna",
        "standard": "gpt-6.1-terra",
        "deep": "gpt-6.2-sol",
    },
    "anthropic": {
        "basic": "claude-haiku-5-5",
        "standard": "claude-sonnet-5-6",
        "deep": "claude-opus-5-6",
    },
}
MODELS: dict[Provider, dict[ReviewDepth, str]] = {
    provider: {
        depth: os.getenv(f"{provider}_model_{depth}".upper(), "").strip() or default
        for depth, default in models.items()
    }
    for provider, models in DEFAULT_MODELS.items()
}


def has_key(provider: Provider) -> bool:
    key = ANTHROPIC_API_KEY if provider == "anthropic" else OPENAI_API_KEY
    return bool(key.strip())


def usable_providers() -> list[Provider]:
    if not USE_LLM_REVIEWS:
        return []
    return [provider for provider in PROVIDER_NAMES if has_key(provider)]


def default_provider() -> Provider:
    return next(iter(usable_providers()), "openai")


def validate_provider_keys() -> None:
    if USE_LLM_REVIEWS and not usable_providers():
        raise RuntimeError(
            "Arch Sentinel cannot start: AI review is on, but no provider key is set. "
            "Set OPENAI_API_KEY or ANTHROPIC_API_KEY in .env or in the process "
            "environment, or set USE_LLM_REVIEWS=false."
        )


def model_for(provider: Provider, review_depth: ReviewDepth) -> str:
    return MODELS[provider][review_depth]


def why_ai_failed(provider: Provider, review_depth: ReviewDepth) -> str:
    if not has_key(provider):
        return f"no {PROVIDER_NAMES[provider]} API key is set"
    return f"the call to {model_for(provider, review_depth)} failed"
