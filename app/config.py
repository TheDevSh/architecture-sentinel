import os

from dotenv import load_dotenv

from app.models.validation import ReviewDepth

load_dotenv()

USE_LLM_REIVEWS = os.getenv("USE_LLM_REIVEWS", "false").lower() in {
    "1",
    "true",
    "yes",
}
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY", "").strip()
ANTHROPIC_API_KEY = os.getenv("ANTHROPIC_API_KEY", "").strip()
OPENAI_MODELS_BY_DEPTH = {
    "basic": os.getenv("OPENAI_MODEL_BASIC", "").strip() or "gpt-4o-mini",
    "standard": os.getenv("OPENAI_MODEL_STANDARD", "").strip()
    or os.getenv("OPENAI_MODEL", "").strip()
    or "gpt-4o",
}
ANTHROPIC_MODEL_DEEP = os.getenv("ANTHROPIC_MODEL_DEEP", "").strip() or "claude-opus-5-6"
USE_LLM_VALIDATOR_DEFAULT = os.getenv("USE_LLM_VALIDATOR", "false").lower() in {
    "1",
    "true",
    "yes",
}


def validate_provider_keys() -> None:
    provider_keys = {
        "OPENAI_API_KEY": OPENAI_API_KEY,
        "ANTHROPIC_API_KEY": ANTHROPIC_API_KEY,
    }
    missing = [name for name, value in provider_keys.items() if not value.strip()]
    if missing:
        raise RuntimeError(
            f"Arch Sentinel cannot start: missing required provider keys: "
            f"{', '.join(missing)}. Set them in .env or in the process environment."
        )


def llm_enabled(review_depth: ReviewDepth) -> bool:
    api_key = ANTHROPIC_API_KEY if review_depth == "deep" else OPENAI_API_KEY
    return USE_LLM_REIVEWS and bool(api_key)
