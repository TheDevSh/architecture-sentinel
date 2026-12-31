"""Keyword checks for when AI is off.

Words cannot be trusted to carry their full meaning, so the rules are cautious. They
decide only on plain statements such as "no authentication" or "TLS is disabled". A
sentence with any other negative or uncertain word is "not assessed", and so is
anything the input does not mention.
"""

import logging
import re
from collections.abc import Sequence
from dataclasses import dataclass
from functools import lru_cache

from app.agents.overview import rules_overview
from app.agents.scoring import score_from_findings
from app.models.design_review import (
    DesignFinding,
    DesignReviewRequest,
    DesignReviewResponse,
    SpecialistCheck,
)

logger = logging.getLogger(__name__)

# Words that can reverse or weaken a statement. A clause with one of these is trusted
# only when it is one of the plain statements below.
_DOUBT_RE = re.compile(
    r"\b(?:no|not|never|none|nothing|nobody|neither|nor|without|lack\w*|missing|absent|"
    r"cannot|\w+n't|disabled?|off|remov\w+|except|unless|only|reject\w*|block(?:s|ed)|"
    r"den(?:y|ies|ied)|refus\w+|redirect\w*|fail(?:s|ed)?|if|should|would|could|might|may|"
    r"will|plan(?:s|ned)?|todo|to do|tbd|later|future|soon|used to|previously|formerly|now|instead|need(?:s|ed)?|optional\w*)\b",
    re.IGNORECASE,
)
_BE = r"(?:is|are|was|were|has been|have been)"
_FILLER = r"(?:any |an? |the |user |proper )?"
_ITEM = r"[\w-]+(?: [\w-]+)?"
_SETUP = (
    r"(?:enabled|configured|set up|used|in use|in place|implemented|supported|present|"
    r"available|provided|enforced|turned on|added)"
)
# A new statement starts after "and" or a comma, or at "with no", as in
# "PostgreSQL is a single instance with no standby".
_CLAUSE_RE = re.compile(
    r"[;\n]|[.!?](?=\s|$)|,?\s+\bbut\b\s+"
    r"|,?\s+\band\b\s+(?=(?:no|without|the|each|every|all|an?|users?|there|it|they)\b)"
    r"|,\s+(?=(?:the|each|every|all|users?|there|it|they)\b)"
    r"|\s+\bwith\b\s+(?=no\b)",
    re.IGNORECASE,
)
_CAMEL_RE = re.compile(r"(?<=[a-z])(?=[A-Z])")


@dataclass(frozen=True)
class KeywordRule:
    area: str
    looked_for: str
    # Regex for words that show the concern was thought about.
    present: str
    finding: DesignFinding
    # Regex for the words whose plain absence is the problem, as in "no TLS". Narrower
    # than `present`: "no MFA" does not mean that there is no sign-in.
    absent: str | None = None
    # Regex for words that state the problem directly, such as "unencrypted".
    problem: str | None = None
    # Regex for what the rule is about; without a match it does not apply.
    applies_to: str | None = None
    # Set when one good example is enough, even if part of the design lacks it.
    present_wins: bool = False

    def failed(self, clauses: Sequence[str]) -> bool | None:
        """True for a stated problem, False when only mentioned, None when unclear."""
        if self.applies_to and not any(_search(self.applies_to, c) for c in clauses):
            return None
        results = {self._judge(clause) for clause in clauses}
        if self.present_wins and False in results:
            return False
        if True in results:
            return True
        return False if results <= {False, None} and False in results else None

    def _judge(self, clause: str) -> bool | str | None:
        """Judge one clause. "unclear" blocks a "mentioned" result; None is silence."""
        if self.absent:
            rest = _plain_absence(self.absent).sub(" ", clause)
            if rest != clause:
                return "unclear" if _DOUBT_RE.search(rest) else True
        doubtful = _DOUBT_RE.search(clause) is not None
        solved = self.present_wins and _search(self.present, clause)
        if self.problem and not solved and _search(self.problem, clause):
            return "unclear" if doubtful else True
        if _search(self.present, clause):
            return "unclear" if doubtful else False
        return None


@lru_cache
def _plain_absence(word: str) -> re.Pattern[str]:
    """Match "no X", "no Y or X", "X is disabled", "X is not set up", "does not use X"."""
    word = f"(?:{word})"
    return re.compile(
        rf"\b(?:no|without|lacks?|lacking|missing) {_FILLER}{word}(?:,? or {_ITEM})?"
        rf"|\b(?:no|without) (?:{_ITEM}, )*{_ITEM},? or {_FILLER}{word}"
        rf"|\b(?:do|does|did)(?: not|n't) (?:use|have|support|require|enforce|include) {_FILLER}{word}"
        rf"|\b(?:is|are|was|were)(?: not|n't) {_FILLER}{word}"
        rf"|{word} (?:{_BE} )?(?:currently |still |all )?(?:disabled|turned off|missing|absent|off)\b"
        rf"|{word} (?:(?:is|are|was|were|has|have)(?: not|n't)|{_BE} not) (?:been |yet )*{_SETUP}\b",
        re.IGNORECASE,
    )


_RESULTS = {True: "issue_found", False: "mentioned", None: "not_assessed"}


def _search(pattern: str, text: str) -> bool:
    return re.search(pattern, text, re.IGNORECASE) is not None


def _read_clauses(request: DesignReviewRequest) -> list[str]:
    # A line break in prose does not end a sentence, but each diagram line stands alone.
    context = re.sub(r"\n(?!\s*(?:\n|[-*\u2022]|\d+[.)]))", " ", request.context or "")
    text = f"{request.diagram_text or ''}\n{context}".replace("\u2019", "'")
    # Read "orders_db" and "single-region" as separate words, but keep arrows.
    text = re.sub(r"(?<=\w)[-_](?=\w)", " ", text)
    clauses = [re.sub(r"\s+", " ", c).strip() for c in _CLAUSE_RE.split(text)]
    # Also read "AuthService" as "Auth Service".
    split = [_CAMEL_RE.sub(" ", clause) for clause in clauses]
    return [clause for clause in dict.fromkeys(clauses + split) if clause]


def review_with_rules(
    specialist: str, request: DesignReviewRequest, rules: Sequence[KeywordRule]
) -> DesignReviewResponse:
    clauses = _read_clauses(request)
    results = [(rule, rule.failed(clauses)) for rule in rules]
    findings = [rule.finding.model_copy(deep=True) for rule, failed in results if failed]
    checks = [
        SpecialistCheck(
            specialist=specialist,
            area=rule.area,
            looked_for=rule.looked_for,
            result=_RESULTS[failed],
        )
        for rule, failed in results
    ]
    logger.info(
        "%s-agent: rule-based review completed with %s finding(s)",
        specialist,
        len(findings),
    )
    return DesignReviewResponse(
        agent=f"{specialist}-agent",
        # Rules cannot confirm that anything is right, so they never give 100.
        score=score_from_findings(findings) if findings else None,
        summary=f"Rule-based {specialist} review found {len(findings)} issue(s).",
        overview=rules_overview(specialist, request, checks, findings),
        findings=findings,
        recommendations=[finding.recommendation for finding in findings],
    )


DATABASE = (
    r"\b(?:databases?|db|postgres\w*|mysql|mariadb|mongo\w*|oracle|sql server|aurora|"
    r"rds|dynamodb|cassandra|timescaledb)\b"
)
_COPY = r"replicas?|replication|standby|fail[- ]?over"
DATABASE_COPY = rf"\b(?:{_COPY}|replicat\w+|multi[- ]?az|read cop(?:y|ies))\b"
DATABASE_COPY_ABSENT = rf"\b(?:{_COPY})\b"
_ONE = r"\b(?:single|one)"
_HOST = r"(?:instance|node|server|copy|machine)\b"
DATABASE_SINGLE = (
    rf"{DATABASE}(?: \w+){{0,4}}? (?:a )?{_ONE} {_HOST}"
    rf"|{_ONE} {_HOST} (?:of |for )?(?:the |our )?(?:\w+ )?{DATABASE}"
    rf"|{_ONE} (?:\w+ )?{DATABASE} {_HOST}"
    rf"|{_ONE} instance of (?:each|every)\b"
)
ASYNC = (
    r"\bqueues?\b|\bkafka\b|\brabbitmq\b|\bsqs\b|\bsns\b|\bmsk\b|\bkinesis\b|\bpub/?sub\b|"
    r"\bnats\b|\bpulsar\b|\bcelery\b|\bservice bus\b|\bevent ?(?:bridge|bus|hubs?|driven|"
    r"stream\w*)\b|\bmessage (?:broker|bus)\b|\bmqtt\b|\basync\w*|"
    r"\b(?:background|queue|job) workers?\b"
)
# Synchronous replication is a good thing, not blocking work.
SYNCHRONOUS = (
    r"^(?!.*\b(?:replicat\w+|standby|commits?)\b)"
    r".*(?:(?<!non )\bblocking\b|\bsynchronous(?:ly)?\b|\bwaits? (?:for|until)\b)"
)
