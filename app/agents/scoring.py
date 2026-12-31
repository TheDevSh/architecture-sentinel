from app.models.design_review import DesignFinding

SEVERITY_ORDER = {"CRITICAL": 0, "HIGH": 1, "MEDIUM": 2, "LOW": 3}
# frontend/app.js shows the same points and limits.
# Points each finding takes off.
SEVERITY_POINTS = {"CRITICAL": 10, "HIGH": 7.5, "MEDIUM": 5, "LOW": 2.5}
# The highest score allowed while there is a finding this severe.
SCORE_LIMITS = {"CRITICAL": 50, "HIGH": 75}


def score_from_findings(findings: list[DesignFinding]) -> float:
    points = sum(SEVERITY_POINTS[f.severity] for f in findings)
    return limit_score(max(100 - points, 0), findings)


def limit_score(score: float, findings: list[DesignFinding]) -> float:
    """Keep a serious finding from being hidden behind a high score."""
    return min([score, *(SCORE_LIMITS.get(f.severity, 100) for f in findings)])


def sort_findings(findings: list[DesignFinding]) -> list[DesignFinding]:
    return sorted(findings, key=lambda f: SEVERITY_ORDER[f.severity])
