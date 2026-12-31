from typing import Literal

from pydantic import BaseModel, ConfigDict

StandardCategory = Literal["design", "security", "cost", "availability", "resiliency"]


class StandardSource(BaseModel):
    model_config = ConfigDict(extra="forbid")

    framework: Literal["AWS", "Azure", "Google Cloud"]
    ref: str
    url: str


class StandardReference(BaseModel):
    """A standard as shown to users. No sources means it is this project's own check."""

    model_config = ConfigDict(extra="forbid")

    id: str
    title: str
    sources: list[StandardSource]


class ArchitectureStandard(StandardReference):
    check: str
    # None applies to every system; otherwise the system type it is meant for.
    applies_to: str | None
