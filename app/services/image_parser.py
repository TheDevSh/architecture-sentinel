import base64
import io
import logging
import re
from dataclasses import dataclass
from functools import lru_cache

from langchain_core.messages import HumanMessage
from PIL import Image

from app import config
from app.models.validation import Provider, ReviewDepth
from app.prompts.image_parsing import IMAGE_PARSING_PROMPT
from app.services.llm import ReviewChatModel, get_chat_model

logger = logging.getLogger(__name__)

_DATA_URL_PREFIX = re.compile(r"^data:image/[a-zA-Z0-9.+-]+;base64,", re.IGNORECASE)


_MEDIA_TYPES = {
    "PNG": "image/png",
    "JPEG": "image/jpeg",
    "WEBP": "image/webp",
    "GIF": "image/gif",
}
_UNSUPPORTED_MESSAGE = (
    "The image is damaged or not a supported type. Use PNG, JPEG, WebP, or GIF. "
    "The web page also accepts SVG and converts it to PNG."
)


@dataclass(frozen=True)
class ImageReading:
    text: str
    # None when local OCR read the image.
    model: str | None = None


class ImageInputError(ValueError):
    """The uploaded image cannot be used. The message is safe to show to users."""


class ImageAIError(RuntimeError):
    """AI is on but could not read the image. The message is safe to show to users."""


def _strip_data_url(image_base64: str) -> str:
    return _DATA_URL_PREFIX.sub("", image_base64.strip())


def _decode_image_bytes(image_base64: str) -> tuple[str, bytes]:
    """Return the image's real media type and bytes, or raise ImageInputError."""
    try:
        image_bytes = base64.b64decode(_strip_data_url(image_base64), validate=True)
    except ValueError as exc:
        raise ImageInputError("The image is not valid base64.") from exc
    try:
        with Image.open(io.BytesIO(image_bytes)) as image:
            image_format = image.format
    except (OSError, Image.DecompressionBombError) as exc:
        raise ImageInputError(_UNSUPPORTED_MESSAGE) from exc
    if image_format not in _MEDIA_TYPES:
        raise ImageInputError(_UNSUPPORTED_MESSAGE)
    return _MEDIA_TYPES[image_format], image_bytes


@lru_cache(maxsize=1)
def _get_ocr_engine():
    from rapidocr_onnxruntime import RapidOCR

    return RapidOCR()


def _parse_with_ocr(image_bytes: bytes) -> str:
    logger.info("image-parser: using local OCR (no LLM)")
    try:
        image = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    except (OSError, Image.DecompressionBombError) as exc:
        raise ImageInputError(_UNSUPPORTED_MESSAGE) from exc
    engine = _get_ocr_engine()
    result, _ = engine(image)

    if not result:
        raise ImageInputError(
            "OCR found no readable text in the image. "
            "Try a clearer diagram, or paste diagram_text manually."
        )

    # RapidOCR returns rows like [box, text, confidence]
    lines = [item[1].strip() for item in result if len(item) > 1 and item[1].strip()]
    text = "\n".join(lines).strip()
    if not text:
        raise ImageInputError("OCR returned empty diagram text.")

    logger.info("image-parser: OCR extracted %s characters", len(text))
    return text


def _parse_with_llm(
    chat_model: ReviewChatModel, image_bytes: bytes, media_type: str
) -> str:
    raw_b64 = base64.b64encode(image_bytes).decode("ascii")
    data_url = f"data:{media_type};base64,{raw_b64}"

    logger.info("image-parser: calling vision model=%s", chat_model.model)
    message = HumanMessage(
        content=[
            {"type": "text", "text": IMAGE_PARSING_PROMPT},
            {"type": "image_url", "image_url": {"url": data_url}},
        ]
    )
    response = chat_model.invoke([message])
    text = response.text.strip()
    if not text:
        raise ValueError("Vision LLM returned empty diagram text.")

    logger.info("image-parser: LLM extracted %s characters", len(text))
    return text


def parse_architecture_image(
    image_base64: str,
    *,
    review_depth: ReviewDepth = "standard",
    provider: Provider = "openai",
) -> str:
    """Extract diagram text with AI when it is on, or local OCR when it is off."""
    return read_architecture_image(
        image_base64, review_depth=review_depth, provider=provider
    ).text


def read_architecture_image(
    image_base64: str,
    *,
    review_depth: ReviewDepth = "standard",
    provider: Provider = "openai",
) -> ImageReading:
    """Extract diagram text and say which model read it.

    OCR is only for when AI is off. A failed AI call raises ImageAIError instead,
    because OCR misses arrows and would quietly weaken the review.
    """
    media_type, image_bytes = _decode_image_bytes(image_base64)

    try:
        chat_model = get_chat_model(provider, review_depth)
        if chat_model is not None:
            text = _parse_with_llm(chat_model, image_bytes, media_type)
            return ImageReading(text, chat_model.model)
    except Exception as exc:
        logger.warning("image-parser: vision LLM failed (%s)", type(exc).__name__)
        why = config.why_ai_failed(provider, review_depth)
        raise ImageAIError(
            f"AI could not read this image because {why}. Try again, choose another "
            "AI provider or depth, or paste the diagram as text without the image."
        ) from exc

    return ImageReading(_parse_with_ocr(image_bytes))
