import logging

from app.agents.keyword_rules import DATABASE, KeywordRule, review_with_rules
from app.agents.overview import llm_overview, not_assessed
from app.agents.scoring import score_from_findings
from app.models.design_review import (
    DesignFinding,
    DesignReviewRequest,
    DesignReviewResponse,
)
from app.models.security_review import SecurityReviewLLMOutput
from app.prompts.security_review import SECURITY_REVIEW_PROMPT
from app.services.llm import invoke_diagram_prompt
from app.services.standards import keep_known_standards

logger = logging.getLogger(__name__)

RULES = (
    KeywordRule(
        area="Authentication",
        looked_for="A sign-in or identity mechanism.",
        present=(
            r"\bauth\b|\bauthenticat\w*|\bauthoriz\w*|\boauth2?\b|\boidc\b|\bsaml\b|"
            r"\bjwt\b|\bsso\b|\bmfa\b|\biam\b|\bcognito\b|\bkeycloak\b|\bokta\b|\bauth0\b|"
            r"\bentra\b|\bactive directory\b|\bldap\b|\bkerberos\b|\bpasskeys?\b|"
            r"\bidentity (?:provider|server|service|platform)\b|\bsign(?:s|ed)?[- ]?in\b|"
            r"\blog(?:s|ged)?[- ]?in\b"
        ),
        absent=r"\b(?:auth|authentication|sign ?in|log ?in|identity provider)\b",
        problem=r"\bunauthenticated\b|\banyone can (?:call|access|use|reach|read|write)\b",
        finding=DesignFinding(
            severity="HIGH",
            category="Security",
            issue="The input says some access has no authentication.",
            impact="Anyone who can reach it can use it.",
            recommendation="Require sign-in through an identity provider before access.",
            standards=["SEC-01"],
        ),
    ),
    KeywordRule(
        area="Encryption",
        looked_for="HTTPS, TLS, or other encryption.",
        present=r"\bhttps\b|\bm?tls\b|\bssl\b|\bwss\b|\bencrypt\w*|\bcertificate manager\b",
        absent=r"\b(?:https|m?tls|ssl|encryption|encrypted)\b",
        problem=r"\bunencrypted\b|\bplain ?text\b|\bplain http\b",
        finding=DesignFinding(
            severity="HIGH",
            category="Security",
            issue="The input says some traffic or data has no encryption.",
            impact="Someone on the network or with access to storage could read it.",
            recommendation="Use TLS for all traffic and encrypt sensitive data stores.",
            standards=["SEC-05"],
        ),
    ),
    KeywordRule(
        area="Database exposure",
        looked_for="A private network around the database, or a public route to it.",
        applies_to=DATABASE,
        present=(
            r"\bprivate (?:\w+ )?(?:subnets?|networks?|link|endpoints?)\b|\bvpc\b|"
            r"\bsecurity groups?\b|\bdatabase subnets?\b"
        ),
        problem=(
            rf"^(?=.*{DATABASE}).*"
            r"\b(?:public ip|publicly|exposed to the internet)\b"
        ),
        finding=DesignFinding(
            severity="HIGH",
            category="Security",
            issue="The input says the database can be reached from a public network.",
            impact="Attackers can try to reach the data directly.",
            recommendation="Move the database to a private network and limit who can connect.",
            standards=["SEC-03"],
        ),
    ),
)


class SecurityAgent:
    def review(self, request: DesignReviewRequest) -> DesignReviewResponse:
        try:
            response = self._llm_review(request)
            if response is not None:
                return response
        except Exception as exc:
            logger.warning("security-agent: LLM failed (%s), not assessed", type(exc).__name__)
            return not_assessed("security", request)
        logger.info("security-agent: LLM off, using rules")
        return self._rule_based_review(request)

    def _llm_review(self, request: DesignReviewRequest) -> DesignReviewResponse | None:
        result = invoke_diagram_prompt(
            request, SECURITY_REVIEW_PROMPT, SecurityReviewLLMOutput
        )
        if result is None:
            return None

        findings = keep_known_standards("security", result.findings)
        score = score_from_findings(findings)
        logger.info(
            "security-agent: LLM review completed with %s finding(s)", len(findings)
        )

        return DesignReviewResponse(
            agent="security-agent",
            score=score,
            summary=f"LLM security review: {result.summary}",
            overview=llm_overview("security", request, result, findings),
            findings=findings,
            recommendations=[finding.recommendation for finding in findings],
        )

    def _rule_based_review(self, request: DesignReviewRequest) -> DesignReviewResponse:
        return review_with_rules("security", request, RULES)
