from typing import List, Literal, Optional

from pydantic import BaseModel, Field

ReviewDepth = Literal["basic", "standard", "deep"]
Provider = Literal["openai", "anthropic"]


class DiagramValidationResult(BaseModel):
    is_valid: bool
    score: int = Field(ge=0, le=100)
    reasons: List[str] = Field(default_factory=list)
    validator: Literal["rule-based", "llm", "pipeline"] = "pipeline"
    diagram_text: Optional[str] = None
    detected_format: Optional[str] = None


class DiagramValidationLLMOutput(BaseModel):
    is_valid: bool
    score: int = Field(ge=0, le=100)
    reasons: List[str] = Field(default_factory=list)
    summary: str


class PreparedReviewInput(BaseModel):
    diagram_text: str
    context: Optional[str] = None
    review_depth: ReviewDepth = "standard"
    provider: Provider = "openai"
    validation: DiagramValidationResult
    image_parsed: bool = False
    # The user checked the text read from the image before the review.
    image_text_checked: bool = False
    # Set when the uploaded image could not be used.
    image_error: Optional[str] = None
    # Set when AI is on but could not check the diagram. Rules do not step in.
    ai_error: str | None = None
