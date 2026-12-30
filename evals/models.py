from pathlib import Path
from typing import Literal, Self

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

from app.models.design_review import DesignFinding
from app.models.validation import ReviewDepth
from evals.topics import TOPICS

DATASET_DIR = Path(__file__).parent / "datasets"

AgentName = Literal["design", "security", "cost", "availability", "resiliency"]
Verdict = Literal["grounded", "omission", "unsupported", "contradicted"]


class ValidationCase(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    diagram_text: str
    should_accept: bool


class ReviewInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    id: str
    diagram_text: str
    context: str | None = None


class ReviewCase(ReviewInput):
    # Issues each specialist should report.
    expected: dict[AgentName, list[str]] = Field(default_factory=dict)
    # Issues the diagram or context already addresses, so reporting them is wrong.
    forbidden: dict[AgentName, list[str]] = Field(default_factory=dict)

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


class EvalReport(BaseModel):
    mode: Literal["rules", "live"]
    review_depth: ReviewDepth
    model: str | None
    judge_model: str | None = None
    validation: list[ValidationResult]
    reviews: list[AgentResult]
    # Review cases the validation gate rejected, so no specialist ran.
    rejected_review_cases: list[str]
    # What was reviewed, so a saved report can be judged after the dataset changes.
    review_inputs: list[ReviewInput] = Field(default_factory=list)


def load_validation_cases() -> list[ValidationCase]:
    return TypeAdapter(list[ValidationCase]).validate_json(
        (DATASET_DIR / "validation.json").read_bytes()
    )


def load_review_cases() -> list[ReviewCase]:
    return TypeAdapter(list[ReviewCase]).validate_json(
        (DATASET_DIR / "reviews.json").read_bytes()
    )
