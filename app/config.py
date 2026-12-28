import os

from dotenv import load_dotenv

load_dotenv()

USE_LLM_REIVEWS = os.getenv("USE_LLM_REIVEWS", "false").lower() in {
    "1",
    "true",
    "yes",
}
OPENAI_API_KEY = os.getenv("OPENAI_API_KEY")
OPENAI_MODELS_BY_DEPTH = {
    "basic": os.getenv("OPENAI_MODEL_BASIC", "").strip() or "gpt-4o-mini",
    "standard": os.getenv("OPENAI_MODEL_STANDARD", "").strip()
    or os.getenv("OPENAI_MODEL", "").strip()
    or "gpt-4o",
    "deep": os.getenv("OPENAI_MODEL_DEEP", "").strip() or "gpt-4.1",
}
USE_LLM_VALIDATOR_DEFAULT = os.getenv("USE_LLM_VALIDATOR", "false").lower() in {
    "1",
    "true",
    "yes",
}


def llm_enabled() -> bool:
    return USE_LLM_REIVEWS and bool(OPENAI_API_KEY)
