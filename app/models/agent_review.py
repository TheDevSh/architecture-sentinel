from pydantic import BaseModel

from app.models.design_review import DesignFinding, ReviewCheck


class AgentLLMOutput(BaseModel):
    """What every specialist LLM returns. Field order is generation order."""

    understanding: str
    checks: list[ReviewCheck]
    findings: list[DesignFinding]
    summary: str
