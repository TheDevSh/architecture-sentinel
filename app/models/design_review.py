from datetime import datetime

from pydantic import BaseModel, Field, model_validator
from typing import List, Literal, Optional

from app import config
from app.models.standards import StandardReference
from app.models.validation import DiagramValidationResult, Provider, ReviewDepth


Severity = Literal["LOW", "MEDIUM", "HIGH", "CRITICAL"]


class DesignFinding(BaseModel):
    severity: Severity
    category: str
    issue: str
    impact: str
    recommendation: str
    # IDs from app/standards/*.json.
    standards: list[str] = Field(default_factory=list)


CheckResult = Literal["issue_found", "no_issue", "not_assessed"]


class ReviewCheck(BaseModel):
    area: str
    looked_for: str
    result: CheckResult


class SpecialistCheck(ReviewCheck):
    specialist: str
    # Rules can see that an area is mentioned, but not whether it is done well.
    result: CheckResult | Literal["mentioned"]


class ReviewOverview(BaseModel):
    """Explains the review: what was understood, how, what was checked, and why."""

    # "none" means nothing was assessed.
    review_method: Literal["llm", "rules", "none"]
    # Specialists in a full review that could not assess the design.
    not_assessed: list[str] = Field(default_factory=list)
    # The model that wrote the findings, or None when only rules ran.
    model: str | None = None
    # AI answers behind this review, and how many came from an earlier review.
    ai_answers: int = 0
    reused_answers: int = 0
    # When the oldest reused answer was given.
    reused_from: datetime | None = None
    understanding: str
    approach: list[str]
    checks: list[SpecialistCheck]
    conclusion: str
    # Details of every standard the findings cite.
    standards: list[StandardReference] = Field(default_factory=list)


class DesignReviewRequest(BaseModel):
    """Accept either diagram text, a base64 image, or both."""

    diagram_text: Optional[str] = None
    diagram_image_base64: Optional[str] = None
    diagram_image_media_type: str = "image/png"
    # Text already read from an image and checked by the user. Used instead of the image.
    image_text: str | None = None
    context: Optional[str] = None
    review_depth: ReviewDepth = "standard"
    provider: Provider = Field(default_factory=config.default_provider)
    # Ask the AI again instead of reusing earlier answers.
    fresh: bool = False

    @model_validator(mode="after")
    def require_diagram_input(self) -> "DesignReviewRequest":
        text = (self.diagram_text or "").strip()
        image = (self.diagram_image_base64 or "").strip()
        image_text = (self.image_text or "").strip()
        if not text and not image and not image_text:
            raise ValueError(
                "Provide diagram_text, diagram_image_base64, and/or image_text."
            )
        return self


class ImageReadRequest(BaseModel):
    diagram_image_base64: str = Field(min_length=1)
    review_depth: ReviewDepth = "standard"
    provider: Provider = Field(default_factory=config.default_provider)
    # Ask the AI again instead of reusing earlier answers.
    fresh: bool = False


class ImageReadResponse(BaseModel):
    image_text: str
    # None when local OCR read the image. OCR reads words but not arrows.
    model: str | None = None
    # When this image was first read, if the answer is reused.
    reused_from: datetime | None = None


class ProviderOption(BaseModel):
    id: Provider
    name: str
    models: dict[ReviewDepth, str]


class ReviewOptions(BaseModel):
    ai_on: bool
    # Only providers that have a key. Empty when AI is off.
    providers: list[ProviderOption]


class DesignReviewResponse(BaseModel):
    agent: str = "design-agent"
    # None when the specialist could not assess the design.
    score: float | None
    summary: str
    overview: ReviewOverview | None = None
    findings: List[DesignFinding]
    recommendations: List[str]


class ArchitectureReviewResponse(BaseModel):
    # None when no specialist could assess the design.
    overall_score: float | None
    summary: str
    overview: ReviewOverview | None = None
    findings: List[DesignFinding]
    recommendations: List[str]
    agent_results: dict[str, DesignReviewResponse]
    agents_run: List[str]
    validation: Optional[DiagramValidationResult] = None
    image_parsed: bool = False
