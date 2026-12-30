"""Topics used to match free-form findings to labels.

A finding matches a topic when every regex for that topic hits its `issue` text.
Only `issue` is searched: recommendations often name components that are not the
problem being reported.

Some topics come in a broad and a narrow form. Use the broad one for `expected`
labels, and the narrow one for `forbidden` labels when a design covers only part
of the concern. A queue elsewhere does not make a complaint about one named
synchronous call wrong, but it does make "no async processing" wrong.
"""

import re

_ABSENT = (
    r"\b(?:no|not|none|lacks?|lacking|lack of|missing|without|absent|absence|"
    r"unclear|undefined|unspecified|insufficient)\b"
)
_DATABASE = r"\b(?:databases?|db|postgres\w*|mysql|mongo\w*|data ?stores?|rds)\b"
_ENCRYPTION_GAP = (
    rf"{_ABSENT}|unencrypted|plain ?text",
    r"encrypt|\btls\b|\bssl\b|\bhttps\b|plain ?text",
)
_ASYNC_GAP = (
    rf"{_ABSENT}|\bsynchronous",
    r"\bsynchronous|\basync|queue|event[- ](?:driven|stream)|decoupl",
)
# Skips findings about encryption at rest only.
_IN_TRANSIT = r"^(?!(?!.*transit).*\bat rest\b)"

TOPICS: dict[str, tuple[str, ...]] = {
    "missing_auth": (
        rf"{_ABSENT}|unauthenticated|unauthorized",
        r"authenticat|authoriz|\bauth\b|identity",
    ),
    "missing_encryption": _ENCRYPTION_GAP,
    "missing_transit_encryption": (*_ENCRYPTION_GAP, _IN_TRANSIT),
    # Narrow: skips findings limited to traffic between internal components.
    "missing_client_encryption": (
        *_ENCRYPTION_GAP,
        _IN_TRANSIT,
        r"^(?!.*\b(?:internal|inter-service|service-to-service|"
        r"between (?!(?:the )?client))\b)",
    ),
    "exposed_database": (
        _DATABASE,
        r"expos|reachable|public|private|network|direct(?:ly)? access",
    ),
    "database_not_redundant": (
        _DATABASE,
        r"\bsingle\b|replica|failover|high availability|\bha\b|redundan",
    ),
    "missing_async": _ASYNC_GAP,
    # Narrow: skips findings tied to a named (capitalized) component.
    "no_async_anywhere": (
        *_ASYNC_GAP,
        r"^(?!.*\b(?:at|between|for|from|in|to) (?:the )?(?-i:[A-Z]))",
    ),
    "missing_cache": (_ABSENT, r"\bcach|\bcdn\b"),
    "missing_autoscaling": (
        rf"{_ABSENT}|fixed|always[- ]on|over-?provision",
        r"auto-?\s?scal|serverless|fixed|always[- ]on|over-?provision",
    ),
    "redundant_databases": (
        r"\b(?:multiple|redundant|duplicate|separate|several|two|three)\b",
        _DATABASE,
    ),
    "missing_load_balancer": (
        _ABSENT,
        r"load[- ]balanc",
    ),
    "missing_multi_region": (
        rf"{_ABSENT}|\bsingle\b",
        r"\bregion|disaster recovery",
    ),
    "missing_fault_isolation": (
        _ABSENT,
        r"circuit[- ]breaker|\bretr(?:y|ies)\b|timeout|bulkhead|fault[- ]isolation",
    ),
    # Narrow: for designs with timeouts and retries but no circuit breaker.
    "missing_timeouts_or_retries": (
        _ABSENT,
        r"\bretr(?:y|ies)\b|timeout|fault[- ]isolation",
    ),
    "missing_health_checks": (
        _ABSENT,
        r"health[- ]?check|readiness|liveness|\bprobes?\b",
    ),
}


def matches_topic(issue: str, topic: str) -> bool:
    return all(re.search(p, issue, re.IGNORECASE) for p in TOPICS[topic])
