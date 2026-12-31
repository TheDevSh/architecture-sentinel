import re
from dataclasses import dataclass

SUPPORTED_DIAGRAM_FORMATS = ("mermaid", "plantuml", "graphviz", "arrow")

_FENCE_RE = re.compile(
    r"^```(?:mermaid|plantuml|uml|dot|graphviz|d2)?\s*\n(?P<body>.*)\n```$",
    re.IGNORECASE | re.DOTALL,
)
_FRONTMATTER_RE = re.compile(r"^---\s*\n.*?\n---\s*\n", re.DOTALL)
_MERMAID_ALLOWED_RE = re.compile(
    r"^(?:flowchart|graph)\b"
    r"|^(?:C4Context|C4Container|C4Component|C4Dynamic|C4Deployment)\b"
    r"|^architecture-beta\b",
    re.IGNORECASE,
)
_MERMAID_REJECTED_RE = re.compile(
    r"^(?:sequenceDiagram|classDiagram|stateDiagram(?:-v2)?|erDiagram|"
    r"journey|gantt|pie|quadrantChart|requirementDiagram|gitGraph|"
    r"mindmap|timeline|sankey-beta|xychart-beta|block-beta|packet-beta|"
    r"kanban|radar-beta)\b",
    re.IGNORECASE,
)
_MERMAID_EDGE_RE = re.compile(
    r"(?:-->|---|-.->|==>|--x|--o|<-->|Rel\s*\()",
    re.IGNORECASE,
)
_PLANTUML_EDGE_RE = re.compile(r"(?:-->|->|\.\.>|\.>|<--)")
_PLANTUML_CLASS_RE = re.compile(
    r"^\s*(?:abstract\s+)?(?:class|enum)\s+\S", re.IGNORECASE | re.MULTILINE
)
# Packages and interfaces also appear in class diagrams, so they do not count.
_PLANTUML_COMPONENT_RE = re.compile(
    r"^\s*(?:component|node|database|queue|cloud|rectangle|artifact)\s+\S"
    r"|(?:^|[->.])\s*\[[^\]\n]+\]",
    re.IGNORECASE | re.MULTILINE,
)
_GRAPHVIZ_START_RE = re.compile(
    r"^(?:strict\s+)?(?:di)?graph\b",
    re.IGNORECASE,
)
_GRAPHVIZ_EDGE_RE = re.compile(r"(?:->|--)")
_ARROW_EDGE_RE = re.compile(
    r"\S.+\s*(?:-->|->|=>|→|←)\s*.+\S",
)


@dataclass(frozen=True)
class DiagramFormatResult:
    is_valid: bool
    detected_format: str | None
    reasons: list[str]
    normalized_text: str


def supported_formats_message() -> str:
    return (
        "Supported diagram text formats: Mermaid flowchart/C4, PlantUML, "
        "Graphviz DOT, or arrow notation such as "
        "'Client -> API Gateway -> Service'."
    )


def unwrap_diagram_text(text: str) -> str:
    stripped = text.strip()
    fence = _FENCE_RE.match(stripped)
    if fence:
        stripped = fence.group("body").strip()
    stripped = _FRONTMATTER_RE.sub("", stripped, count=1).strip()
    return stripped


def _first_content_line(text: str) -> str:
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("%%") or line.startswith("'") or line.startswith("//"):
            continue
        return line
    return ""


def check_diagram_format(text: str) -> DiagramFormatResult:
    normalized = unwrap_diagram_text(text)
    if not normalized:
        return DiagramFormatResult(
            is_valid=False,
            detected_format=None,
            reasons=["Diagram text is empty after removing markdown fences."],
            normalized_text=normalized,
        )

    first_line = _first_content_line(normalized)
    lowered_first = first_line.lower()

    if lowered_first.startswith("@startuml"):
        return _validate_plantuml(normalized)
    if lowered_first.startswith("@start"):
        return DiagramFormatResult(
            is_valid=False,
            detected_format=None,
            reasons=[
                "Unsupported PlantUML diagram type. Use a component or "
                "deployment diagram that starts with @startuml."
            ],
            normalized_text=normalized,
        )

    if _MERMAID_REJECTED_RE.match(first_line):
        return DiagramFormatResult(
            is_valid=False,
            detected_format=None,
            reasons=[
                "Unsupported Mermaid diagram type. Use flowchart, graph, "
                "C4, or architecture-beta for system architecture."
            ],
            normalized_text=normalized,
        )
    if _MERMAID_ALLOWED_RE.match(first_line):
        return _validate_mermaid(normalized)

    if _GRAPHVIZ_START_RE.match(first_line):
        return _validate_graphviz(normalized)

    if _ARROW_EDGE_RE.search(normalized):
        return DiagramFormatResult(
            is_valid=True,
            detected_format="arrow",
            reasons=["Detected arrow-notation architecture diagram."],
            normalized_text=normalized,
        )

    return DiagramFormatResult(
        is_valid=False,
        detected_format=None,
        reasons=[
            "Diagram text is not in a supported format.",
            supported_formats_message(),
        ],
        normalized_text=normalized,
    )


def _validate_mermaid(text: str) -> DiagramFormatResult:
    if not _MERMAID_EDGE_RE.search(text):
        return DiagramFormatResult(
            is_valid=False,
            detected_format="mermaid",
            reasons=[
                "Mermaid diagram has no component relationships "
                "(expected edges such as '-->' or C4 Rel(...))."
            ],
            normalized_text=text,
        )
    return DiagramFormatResult(
        is_valid=True,
        detected_format="mermaid",
        reasons=["Detected Mermaid architecture diagram."],
        normalized_text=text,
    )


def _validate_plantuml(text: str) -> DiagramFormatResult:
    if "@enduml" not in text.lower():
        return DiagramFormatResult(
            is_valid=False,
            detected_format="plantuml",
            reasons=["PlantUML diagram must include @enduml."],
            normalized_text=text,
        )
    if not _PLANTUML_EDGE_RE.search(text):
        return DiagramFormatResult(
            is_valid=False,
            detected_format="plantuml",
            reasons=["PlantUML diagram has no component relationships."],
            normalized_text=text,
        )
    if _PLANTUML_CLASS_RE.search(text) and not _PLANTUML_COMPONENT_RE.search(text):
        return DiagramFormatResult(
            is_valid=False,
            detected_format="plantuml",
            reasons=[
                "PlantUML class diagrams are not accepted. Use a component "
                "or deployment diagram."
            ],
            normalized_text=text,
        )
    return DiagramFormatResult(
        is_valid=True,
        detected_format="plantuml",
        reasons=["Detected PlantUML architecture diagram."],
        normalized_text=text,
    )


def _validate_graphviz(text: str) -> DiagramFormatResult:
    if "{" not in text or "}" not in text:
        return DiagramFormatResult(
            is_valid=False,
            detected_format="graphviz",
            reasons=["Graphviz DOT diagram must include a '{ ... }' body."],
            normalized_text=text,
        )
    if not _GRAPHVIZ_EDGE_RE.search(text):
        return DiagramFormatResult(
            is_valid=False,
            detected_format="graphviz",
            reasons=["Graphviz DOT diagram has no component relationships."],
            normalized_text=text,
        )
    return DiagramFormatResult(
        is_valid=True,
        detected_format="graphviz",
        reasons=["Detected Graphviz DOT architecture diagram."],
        normalized_text=text,
    )
