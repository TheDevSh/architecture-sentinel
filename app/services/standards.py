"""Loads the architecture standards that specialists review against."""

from functools import lru_cache
from pathlib import Path
from typing import get_args

from pydantic import TypeAdapter

from app.models.design_review import DesignFinding
from app.models.standards import (
    ArchitectureStandard,
    StandardCategory,
    StandardReference,
)

STANDARDS_DIR = Path(__file__).resolve().parent.parent / "standards"


@lru_cache
def load_standards(category: StandardCategory) -> tuple[ArchitectureStandard, ...]:
    return TypeAdapter(tuple[ArchitectureStandard, ...]).validate_json(
        (STANDARDS_DIR / f"{category}.json").read_bytes()
    )


def render_standards(category: StandardCategory) -> str:
    """Compact text for a prompt. Sources are left out: the model only needs IDs."""
    by_type: dict[str | None, list[str]] = {}
    for item in load_standards(category):
        by_type.setdefault(item.applies_to, []).append(
            f"- {item.id} {item.title}: {item.check}"
        )
    general = "\n".join(by_type.pop(None, []))
    specific = "\n".join(
        line
        for system_type, lines in by_type.items()
        for line in (f"{system_type}:", *lines)
    )
    return (
        f"# Standards for every system\n{general}\n\n"
        f"# Standards for matching systems only\n{specific}"
    )


def keep_known_standards(
    category: StandardCategory, findings: list[DesignFinding]
) -> list[DesignFinding]:
    """Drop standard IDs the model made up or borrowed from another specialist."""
    known = {item.id for item in load_standards(category)}
    return [
        finding.model_copy(
            update={
                "standards": [s for s in dict.fromkeys(finding.standards) if s in known]
            }
        )
        for finding in findings
    ]


def cited_standards(findings: list[DesignFinding]) -> list[StandardReference]:
    cited = {standard for finding in findings for standard in finding.standards}
    return [
        StandardReference(id=item.id, title=item.title, sources=item.sources)
        for category in get_args(StandardCategory)
        for item in load_standards(category)
        if item.id in cited
    ]
