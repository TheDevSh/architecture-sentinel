"""Best-effort list of components and connections, read without an LLM."""

import re
from dataclasses import dataclass

from app.validators.formats import check_diagram_format, unwrap_diagram_text

_ARROW_RE = re.compile(
    r"\s*(?:<?[-=.]+(?:left|right|up|down)?[-=.]*>+|<[-=.]+|-{3}|\s--\s|→|←)\s*"
)
# Joins nodes, as in "A & B --> C", but not the words inside a label.
_AND_RE = re.compile(r" & (?![^\[({]*[\])}])")
_PIPE_LABEL_RE = re.compile(r"(>|---)\s*\|[^|]*\|")
_INLINE_LABEL_RE = re.compile(r"--\s+[^->|]+?\s+-->")
_MERMAID_NODE_RE = re.compile(r"^([\w-]+)[\[({>]+(.+?)[\])}]+$")
_MERMAID_GROUP_RE = re.compile(r"^\s*subgraph\s+([\w-]+)\s*\[\"?(.+?)\"?\]\s*$", re.MULTILINE)
_DOT_NODE_RE = re.compile(r'^"?([\w .-]+?)"?\s*\[.*?label\s*=\s*"([^"]+)".*\]$')
_PLANTUML_ALIAS_RE = re.compile(r'(?:"([^"]+)"|\[([^\]]+)\])\s+as\s+(\w+)')
_PLANTUML_BARE_ALIAS_RE = re.compile(
    r"^\s*(?:component|node|database|queue|cloud|rectangle|artifact|storage|actor|participant)"
    r"\s+(\w+)\s+as\s+(\w+)\s*$",
    re.MULTILINE,
)
_C4_NODE_RE = re.compile(r'\b(?!Rel)\w+\(\s*(\w+)\s*,\s*"([^"]+)"')
_C4_DECLARATION_RE = re.compile(r'\b(?!Rel|BiRel)(\w+)\(\s*(\w+)\s*,\s*"[^"]+"')
_C4_LINE_RE = re.compile(r"^\w+\(\s*\w+\s*,")
_C4_EDGE_RE = re.compile(r"\b(Bi)?Rel\w*\(\s*(\w+)\s*,\s*(\w+)")


_PLANTUML_NODE_RE = re.compile(
    r'^(?:(?:component|node|database|queue|cloud|rectangle|artifact|storage|actor|participant)'
    r'\s+(?:"([^"]+)"|\[([^\]]+)\]|(\w+))|\[([^\]]+)\])(?:\s+as\s+\w+)?$'
)
_DOT_BARE_NODE_RE = re.compile(r'^(?:[\w-]+|"[^"]+")$')


@dataclass(frozen=True)
class Connection:
    source: str
    target: str
    two_way: bool = False


@dataclass(frozen=True)
class DiagramFacts:
    components: list[str]
    connections: list[Connection]

    @property
    def connection_count(self) -> int:
        return len(self.connections)


def read_diagram_facts(text: str) -> DiagramFacts:
    diagram_format = check_diagram_format(text).detected_format
    body = unwrap_diagram_text(text)
    labels = {alias: a or b for a, b, alias in _PLANTUML_ALIAS_RE.findall(body)}
    labels.update({alias: name for name, alias in _PLANTUML_BARE_ALIAS_RE.findall(body)})
    labels.update(_C4_NODE_RE.findall(body))
    if diagram_format == "mermaid":
        labels.update(_MERMAID_GROUP_RE.findall(body))
    edges: list[tuple[str, str, bool]] = [
        (source, target, bool(both)) for both, source, target in _C4_EDGE_RE.findall(body)
    ]

    declared = [
        alias for kind, alias in _C4_DECLARATION_RE.findall(body) if "boundary" not in kind.lower()
    ]
    separator = r"[;{}\n]" if diagram_format == "graphviz" else r"\n"
    for raw_line in re.split(separator, body):
        line = raw_line.strip()
        if not line or line.startswith(("%%", "'", "//", "@")):
            continue
        line = _INLINE_LABEL_RE.sub("-->", _PIPE_LABEL_RE.sub(r"\1", line))
        if diagram_format == "graphviz" and _ARROW_RE.search(line):
            line = line.split("[")[0]  # Attributes here describe the edge.
        groups = [
            [_read_node(node, diagram_format, labels) for node in _AND_RE.split(part)]
            for part in _ARROW_RE.split(line)
        ]
        if len(groups) == 1 and (node := _declared_node(line, diagram_format)):
            declared.append(groups[0][0] if diagram_format != "plantuml" else node)
        arrows = [arrow.strip() for arrow in _ARROW_RE.findall(line)]
        for left, arrow, right in zip(groups, arrows, groups[1:]):
            points_left = arrow[0] in "<←"
            points_right = arrow[-1] in ">→"
            if points_left and not points_right:
                left, right = right, left
            two_way = points_left and points_right
            edges.extend((a, b, two_way) for a in left for b in right if a and b)

    named: dict[tuple[str, str], bool] = {}
    for source, target, two_way in edges:
        pair = (labels.get(source, source), labels.get(target, target))
        named[pair] = named.get(pair, False) or two_way
    components = list(
        dict.fromkeys(
            [name for pair in named for name in pair]
            # Boxes that no line touches.
            + [labels.get(node, node) for node in declared if node]
        )
    )
    return DiagramFacts(
        components=components,
        connections=[Connection(*pair, two_way) for pair, two_way in named.items()],
    )


def _declared_node(line: str, diagram_format: str | None) -> str | None:
    """Return the node when a line only declares one. Arrow notation has no such lines."""
    node = line.rstrip(";").strip()
    if _C4_LINE_RE.match(node):
        return None  # Already read from the C4 declarations.
    if diagram_format == "mermaid":
        return node if _MERMAID_NODE_RE.match(node.split(":::")[0]) else None
    if diagram_format == "graphviz":
        if node.split("[")[0].strip().lower() in ("node", "edge", "graph"):
            return None
        return node if _DOT_NODE_RE.match(node) or _DOT_BARE_NODE_RE.match(node) else None
    if diagram_format == "plantuml" and (match := _PLANTUML_NODE_RE.match(node)):
        return next(name for name in match.groups() if name)
    return None


def _read_node(raw: str, diagram_format: str | None, labels: dict[str, str]) -> str:
    """Return the node's id, remembering its label when the text gives one."""
    node = raw.strip().rstrip(";").strip()
    if diagram_format == "mermaid":
        node = node.split(":::")[0]
        if match := _MERMAID_NODE_RE.match(node):
            labels[match[1]] = match[2].strip("[](){}\"'/ ")
            return match[1]
        return node
    if diagram_format == "graphviz":
        if match := _DOT_NODE_RE.match(node):
            labels[match[1]] = match[2]
            return match[1]
        return node.split("[")[0].strip(' "')
    if diagram_format == "plantuml":
        return re.split(r"\s*:\s", node)[0].strip('[]()" ')
    # Arrow notation may be followed by a sentence on the same line.
    # Image transcriptions put connection labels in trailing brackets.
    node = re.sub(r"\s+\[[^\]]*\]$", "", node)
    return re.split(r"\.\s", node)[0].rstrip(".").strip()
