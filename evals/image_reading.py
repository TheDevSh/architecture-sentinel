"""Scores how well an image was turned into text, against its Mermaid source."""

import re

from app.services.diagram_facts import read_diagram_facts
from evals.models import ImageReading, ReviewCase

# The line format that IMAGE_PARSING_PROMPT asks for. Labels may contain arrows.
_LINE_RE = re.compile(r"^\W*(?P<left>\w.*?)\s+(?P<arrow><->|->)\s+(?P<right>.+)$")


def _squash(text: str) -> str:
    return "".join(text.lower().split())


def _find_component(text: str, components: list[str]) -> str:
    """Return the source name this text refers to, or the text itself."""
    without_label = re.sub(r"\s*\[[^\]]*\]", "", text).strip()
    for candidate in (without_label, text):
        squashed = _squash(candidate)
        exact = [name for name in components if _squash(name) == squashed]
        contained = [name for name in components if _squash(name) in squashed]
        if match := exact or sorted(contained, key=len, reverse=True):
            return match[0]
    return without_label or text


def _read_connections(text: str, components: list[str]) -> set[tuple[str, str]]:
    connections: set[tuple[str, str]] = set()
    for line in text.splitlines():
        if match := _LINE_RE.match(line.strip()):
            left = _find_component(match["left"], components)
            right = _find_component(match["right"], components)
            connections.add((left, right))
            if match["arrow"] == "<->":
                connections.add((right, left))
    return connections


def grade_image_reading(case: ReviewCase, prepared_text: str) -> ImageReading | None:
    if not case.image_file:
        return None

    # Leave out pasted text, which would hide what the reader missed.
    text = prepared_text.split("[From image]")[-1].strip()
    facts = read_diagram_facts(case.image_source)
    components_missed = [
        name for name in facts.components if _squash(name) not in _squash(text)
    ]

    read = _read_connections(text, facts.components)
    # Boxes that share a name cannot be told apart, so skip links between them.
    expected = [c for c in facts.connections if c.source != c.target]
    drawn = {(c.source, c.target) for c in expected}
    drawn |= {(c.target, c.source) for c in expected if c.two_way}

    correct = 0
    reversed_, missed = [], []
    for item in expected:
        pair = (item.source, item.target)
        if pair in read or (item.two_way and pair[::-1] in read):
            correct += 1
        elif pair[::-1] in read and pair[::-1] not in drawn:
            reversed_.append(" -> ".join(pair))
        else:
            missed.append(" -> ".join(pair))
    invented = sorted(
        f"{a} -> {b}"
        for a, b in read
        if a != b and (a, b) not in drawn and (b, a) not in drawn
    )
    return ImageReading(
        case_id=case.id,
        components_read=len(facts.components) - len(components_missed),
        components_missed=components_missed,
        connections_total=len(expected),
        connections_read=correct,
        connections_reversed=reversed_,
        connections_missed=missed,
        connections_not_in_source=invented,
        text=text,
    )
