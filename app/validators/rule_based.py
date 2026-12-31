import logging
import re

from app.models.design_review import DesignReviewRequest
from app.models.validation import DiagramValidationResult
from app.services.diagram_facts import read_diagram_facts
from app.validators.formats import check_diagram_format
from app.validators.vocabulary import looks_like_system, recognize

logger = logging.getLogger(__name__)

CONNECTION_PATTERNS = (
    r"->",
    r"-->",
    r"=>",
    r"←",
    r"→",
    r"\bto\b",
    r"\bcalls?\b",
    r"\bconnects?\b",
    r"\bvia\b",
)

CODE_LIKE_PATTERNS = (
    r"\bdef\s+\w+\s*\(",
    r"\bclass\s+\w+\s*[:({]",
    r"\bimport\s+\w+",
    r"\bfunction\s+\w+\s*\(",
    r"\bconsole\.log\b",
    r"\bpublic\s+static\s+void\b",
)

# Arrow notation has no syntax of its own, so code with "->" or "=>" can look like it.
CODE_WITH_ARROWS_RE = re.compile(
    r"^\s*(?:async\s+)?def\s+\w+\s*\("
    r"|^\s*(?:from\s+[\w.]+\s+)?import\s+[\w.*{][^>\n]*$"
    r"|\b(?:const|let|var)\s+[\w{\[][^=\n]*="
    r"|\)\s*=>|=>\s*[{(]"
    r"|\bfn\s+\w+\s*[(<]"
    r"|\w\.\w+\([^()]*\)\s*[.;]"
    r"|\w->\w+\([^()]*\)\s*;",
    re.MULTILINE,
)

UNSUPPORTED_DIAGRAM_RE = re.compile(
    r"^\s*(?:sequence|class|state|er)Diagram\b", re.MULTILINE
)

MIN_LENGTH = 20
MIN_PASS_SCORE = 55


class RuleBasedDiagramValidator:
    """Cheap in-house checks that a diagram looks like high-level architecture."""

    def validate(
        self,
        request: DesignReviewRequest,
        format_source: str | None = None,
        require_format: bool = True,
        image_text: str | None = None,
    ) -> DiagramValidationResult:
        text = (request.diagram_text or "").strip()
        reasons: list[str] = []
        score = 100
        detected_format: str | None = None
        source_for_format = (
            format_source if format_source is not None else text
        )

        if require_format:
            format_result = check_diagram_format(source_for_format)
            detected_format = format_result.detected_format
            reasons.extend(format_result.reasons)
            if not format_result.is_valid:
                result = DiagramValidationResult(
                    is_valid=False,
                    score=0,
                    reasons=reasons,
                    validator="rule-based",
                    diagram_text=text,
                    detected_format=detected_format,
                )
                logger.info(
                    "rule-based-validator: is_valid=%s score=%s format=%s",
                    result.is_valid,
                    result.score,
                    result.detected_format,
                )
                return result
        else:
            detected_format = "image"
            reasons.append(
                "Image-extracted text is exempt from diagram-format restriction."
            )

        if len(text) < MIN_LENGTH:
            reasons.append(
                f"Diagram text is too short ({len(text)} chars); "
                "need a high-level component description."
            )
            score -= 40

        lowered = text.lower()
        # Only boxes that a line touches: loose labels do not make something a system.
        names = [
            name
            for connection in read_diagram_facts(text).connections
            for name in (connection.source, connection.target)
        ]
        if detected_format == "image" and len(names) < 3:
            # OCR rarely sees arrows, so treat each line as a box.
            names = [*names, *text.splitlines()]
        names = list(dict.fromkeys(name.strip() for name in names))
        parts = [name for name in names if recognize(name)]
        is_system = looks_like_system(names)
        if is_system:
            reasons.append(f"Recognized system parts: {', '.join(parts[:8])}.")
        else:
            reasons.append(
                "The boxes do not look like parts of a software system. Name at least two, "
                "including a technical one such as an API, database, or queue. Add the type "
                "to product names, as in 'Orion database', or turn on AI review."
            )
            score -= 30

        has_connection = any(
            re.search(pattern, lowered) for pattern in CONNECTION_PATTERNS
        )
        if not has_connection:
            reasons.append(
                "No component relationships found "
                "(expected arrows like '->' or words like 'calls'/'connects')."
            )
            score -= 20
        else:
            reasons.append("Detected component relationships.")

        code_hits = [
            pattern
            for pattern in CODE_LIKE_PATTERNS
            if re.search(pattern, text, flags=re.IGNORECASE)
        ]
        # The format check does not run on image text, which the user can edit. Check it
        # on its own, so that a valid pasted diagram beside it cannot hide a problem.
        unformatted = image_text or (text if detected_format == "image" else "")
        is_code = bool(CODE_WITH_ARROWS_RE.search(unformatted)) or (
            detected_format == "arrow" and bool(CODE_WITH_ARROWS_RE.search(text))
        )
        is_unsupported = bool(UNSUPPORTED_DIAGRAM_RE.search(unformatted))
        if is_unsupported:
            reasons.append("Sequence, class, state, and ER diagrams are not supported.")
        if code_hits or is_code:
            reasons.append(
                "Looks like source code rather than a high-level architecture diagram."
            )
            score -= 35

        if "class diagram" in lowered or "uml sequence" in lowered:
            reasons.append(
                "Looks like a low-level UML/class/sequence diagram, "
                "not a system architecture overview."
            )
            score -= 25

        score = max(0, min(100, score))
        is_valid = score >= MIN_PASS_SCORE and is_system and not (is_code or is_unsupported)
        if not is_valid:
            score = min(score, MIN_PASS_SCORE - 1)

        if is_valid and not reasons:
            reasons.append("Diagram passed rule-based architecture checks.")

        result = DiagramValidationResult(
            is_valid=is_valid,
            score=score,
            reasons=reasons,
            validator="rule-based",
            diagram_text=text,
            detected_format=detected_format,
        )
        logger.info(
            "rule-based-validator: is_valid=%s score=%s format=%s",
            result.is_valid,
            result.score,
            result.detected_format,
        )
        return result
