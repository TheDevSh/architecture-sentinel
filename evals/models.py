import base64
import mimetypes
from pathlib import Path
from typing import Any, Literal, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from app.models.design_review import DesignFinding, DesignReviewRequest
from app.models.validation import Provider, ReviewDepth
from app.validators.formats import check_diagram_format
from evals.topics import TOPICS

DATASET_DIR = Path(__file__).parent / "datasets"
DIAGRAM_DIR = DATASET_DIR / "diagrams"

AgentName = Literal["design", "security", "cost", "availability", "resiliency"]
Verdict = Literal["grounded", "omission", "unsupported", "contradicted"]


Complexity = Literal["simple", "moderate", "rich"]


class DiagramCase(BaseModel):
    """A diagram given inline, as a text file, as an image, or as text plus image."""

    model_config = ConfigDict(extra="forbid")

    id: str
    diagram_text: str = ""
    diagram_file: str | None = None
    image_file: str | None = None

    @model_validator(mode="after")
    def load_diagram(self) -> Self:
        if self.diagram_file:
            if self.diagram_text:
                raise ValueError(f"{self.id}: use diagram_text or diagram_file, not both")
            self.diagram_text = (DIAGRAM_DIR / self.diagram_file).read_text()
        if self.image_file and not (DIAGRAM_DIR / self.image_file).is_file():
            raise ValueError(f"{self.id}: {self.image_file} does not exist")
        if not self.diagram_text and not self.image_file:
            raise ValueError(f"{self.id}: no diagram")
        return self

    @property
    def format(self) -> str:
        if self.image_file:
            return "text+image" if self.diagram_text else "image"
        return check_diagram_format(self.diagram_text).detected_format or "unsupported"

    @property
    def image_source(self) -> str:
        """The Mermaid text the image was drawn from: what a perfect reader would see."""
        if not self.image_file:
            return ""
        return (DIAGRAM_DIR / self.image_file).with_suffix(".mmd").read_text()

    def to_request(
        self,
        depth: ReviewDepth,
        provider: Provider = "openai",
        context: str | None = None,
    ) -> DesignReviewRequest:
        image: dict[str, str] = {}
        if self.image_file:
            content = (DIAGRAM_DIR / self.image_file).read_bytes()
            image = {
                "diagram_image_base64": base64.b64encode(content).decode("ascii"),
                "diagram_image_media_type": mimetypes.guess_type(self.image_file)[0]
                or "image/png",
            }
        return DesignReviewRequest(
            diagram_text=self.diagram_text or None,
            context=context,
            review_depth=depth,
            provider=provider,
            **image,
        )


class ValidationCase(DiagramCase):
    should_accept: bool


class ReviewInput(BaseModel):
    """What was reviewed, as saved in a report and shown to the judge."""

    model_config = ConfigDict(extra="forbid")

    id: str
    diagram_text: str
    context: str | None = None
    format: str = "unknown"
    complexity: Complexity = "simple"
    system_type: str = "backend"


class ReviewCase(DiagramCase):
    context: str | None = None
    complexity: Complexity = "simple"
    system_type: str = "backend"
    # Issues each specialist should report.
    expected: dict[AgentName, list[str]] = Field(default_factory=dict)
    # Issues the diagram or context already addresses, so reporting them is wrong.
    forbidden: dict[AgentName, list[str]] = Field(default_factory=dict)

    def to_review_input(self) -> ReviewInput:
        # Judge image cases against the source, so misread images count as errors.
        parts = [part for part in (self.diagram_text, self.image_source) if part]
        return ReviewInput(
            id=self.id,
            diagram_text="\n\n[From image]\n".join(parts),
            context=self.context,
            format=self.format,
            complexity=self.complexity,
            system_type=self.system_type,
        )

    @model_validator(mode="after")
    def check_labels(self) -> Self:
        for labels in (self.expected, self.forbidden):
            unknown = {t for topics in labels.values() for t in topics} - TOPICS.keys()
            if unknown:
                raise ValueError(f"{self.id}: unknown topics {sorted(unknown)}")
        for agent, topics in self.expected.items():
            overlap = set(topics) & set(self.forbidden.get(agent, []))
            if overlap:
                raise ValueError(
                    f"{self.id}: {agent} both expects and forbids {sorted(overlap)}"
                )
        return self


class ValidationResult(BaseModel):
    case_id: str
    should_accept: bool
    accepted: bool
    llm_fallback: bool = False

    @property
    def correct(self) -> bool:
        return self.accepted == self.should_accept


class JudgedFinding(BaseModel):
    issue: str
    verdict: Verdict
    reason: str

    @property
    def ungrounded(self) -> bool:
        return self.verdict in ("unsupported", "contradicted")


class AgentResult(BaseModel):
    case_id: str
    agent: AgentName
    found: list[str]
    missed: list[str]
    # Forbidden topic -> the reported issues that matched it.
    false_alarms: dict[str, list[str]]
    forbidden_count: int
    # Matched no label for this case; needs a human to judge.
    unlabelled_findings: list[str]
    # Everything the specialist reported, so saved runs can be regraded.
    findings: list[DesignFinding]
    llm_fallback: bool = False
    judged: list[JudgedFinding] = Field(default_factory=list)
    judge_failed: bool = False


class ImageReading(BaseModel):
    """How much of the source survived reading the image."""

    case_id: str
    components_read: int
    components_missed: list[str]
    connections_total: int = 0
    connections_read: int = 0
    # Drawn one way and read the other.
    connections_reversed: list[str] = Field(default_factory=list)
    connections_missed: list[str] = Field(default_factory=list)
    connections_not_in_source: list[str] = Field(default_factory=list)
    # What the reader wrote, to tell a misread image from a bad review.
    text: str = ""


class EvalReport(BaseModel):
    mode: Literal["rules", "live"]
    review_depth: ReviewDepth
    provider: Provider
    model: str | None
    judge_model: str | None = None
    validation: list[ValidationResult]
    reviews: list[AgentResult]
    # Review cases the validation gate rejected, so no specialist ran.
    rejected_review_cases: list[str]
    image_readings: list[ImageReading] = Field(default_factory=list)
    # What was reviewed, so a saved report can be judged after the dataset changes.
    review_inputs: list[ReviewInput] = Field(default_factory=list)

    @model_validator(mode="before")
    @classmethod
    def add_provider_to_old_reports(cls, data: Any) -> Any:
        """Before reports named the provider, Deep was Claude and the rest OpenAI."""
        if isinstance(data, dict) and "provider" not in data:
            deep = data.get("review_depth") == "deep"
            return {**data, "provider": "anthropic" if deep else "openai"}
        return data


def load_validation_cases() -> list[ValidationCase]:
    return TypeAdapter(list[ValidationCase]).validate_json(
        (DATASET_DIR / "validation.json").read_bytes()
    )


def load_review_cases() -> list[ReviewCase]:
    return TypeAdapter(list[ReviewCase]).validate_json(
        (DATASET_DIR / "reviews.json").read_bytes()
    )
