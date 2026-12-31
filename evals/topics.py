"""Topics used to match free-form findings to labels.

A finding matches a topic when every regex for that topic hits its `issue` text.
Only `issue` is searched: recommendations often name components that are not the
problem being reported.

Some topics come in a broad and a narrow form. Use the broad one for `expected`
labels, and the narrow one for `forbidden` labels when a design covers only part
of the concern. A queue elsewhere does not make a complaint about one named
synchronous call wrong, but it does make "there is no queue" wrong.
"""

import re

_ABSENT = (
    r"\b(?:no|not|none|lacks?|lacking|lack of|missing|without|absent|absence|"
    r"unclear|undefined|unspecified|insufficient)\b"
)
_DATABASE = r"\b(?:databases?|db|postgres\w*|mysql|mongo\w*|data ?stores?|rds)\b"
# "All calls use HTTP" reports missing encryption without naming it.
_PLAIN_HTTP = r"\b(?:plain|blocking|uses?|using|over|via|labell?ed(?: as)?) http\b"
_ENCRYPTION_GAP = (
    rf"{_ABSENT}|unencrypted|plain ?text|{_PLAIN_HTTP}",
    rf"encrypt|\btls\b|\bssl\b|\bhttps\b|plain ?text|{_PLAIN_HTTP}",
)
_ALWAYS_ON = (
    r"fixed|always[- ]on|over-?provision|\brun\w* all (?:day|week)|around the clock|24/7"
)
# Skips findings about encryption at rest only.
_IN_TRANSIT = r"^(?!(?!.*transit).*\bat rest\b)"

# Skips findings that are only about services proving who they are to each other.
_SERVICE_AUTH = (
    r"\b(?:each other|one another|authentication between|service-to-service authentication is)\b|"
    r"\bauthentication for (?:the )?[^.]*(?:→|->)|^service authentication is"
)
_NOT_SERVICE_AUTH = (
    rf"^(?!(?!.*\b(?:users?|customers?|clients?|callers?|patients?|admins?|public|"
    rf"(?:sign|log)s?[- ]?in|encrypt\w*|unencrypted|plain ?text|http)\b).*{_SERVICE_AUTH})"
)

_REDUNDANCY = r"(?:replicas?|standby|failover|high availability|ha|redundan\w*)\b"

# Skips findings about repeating an action safely, which mention retries as the cause.
_NOT_REPEATS = r"^(?!(?!.*(?:timeout|circuit|backoff|limit)).*(?:idempoten|protection against (?:a )?repeat))"

TOPICS: dict[str, tuple[str, ...]] = {
    "missing_auth": (
        rf"{_ABSENT}|unauthenticated|\bunauthorized (?:access|calls?|callers?|requests?)|\banyone can\b",
        r"authenticat|authoriz|\bauth\b|identity|\bprove who|\banyone can call|\b(?:sign|log)s?[- ]?in\b",
        _NOT_SERVICE_AUTH,
        # Such a finding may still mention that users do sign in.
        r"^(?!(?:service-to-service )?authentication (?:between (?!.*?\b(?:users?|clients?|"
        r"customers?)\b.*? is not shown)|is not shown for calls))",
    ),
    "missing_encryption": _ENCRYPTION_GAP,
    "missing_transit_encryption": (*_ENCRYPTION_GAP, _IN_TRANSIT, _NOT_SERVICE_AUTH),
    # Narrow: skips findings limited to traffic between internal components.
    "missing_client_encryption": (
        *_ENCRYPTION_GAP,
        _IN_TRANSIT,
        _NOT_SERVICE_AUTH,
        r"^(?!.*\b(?:internal|inter-service|(?:service|gateway)[- ]to[- ]|"
        r"between (?!(?:the )?client))\b)",
    ),
    "exposed_database": (
        _DATABASE,
        r"expos|reachable|public|private|network|direct(?:ly)? access",
    ),
    "database_not_redundant": (
        _DATABASE,
        # The gap itself must be the missing copy: a finding about backups or regions
        # often mentions the replicas that do exist.
        rf"\bsingle\b(?! region)|not redundan|\bno replacement for a failed instance|"
        rf"{_ABSENT}(?:[^\w.]+\w+){{0,5}}[^\w.]+{_REDUNDANCY}|"
        rf"{_REDUNDANCY}(?: \w+){{0,3}} (?:is|are) (?:not|missing|absent)\b",
    ),
    "users_wait_for_slow_work": (
        r"\bwait|(?<!non-)\bblock|\bsynchronous",
        r"\b(?:users?|customers?|people|callers?|requests?|receipt|e-?mail)\b",
    ),
    "unhandled_traffic_spikes": (
        r"\bspik|\bsurge|\bburst|\bpeak|sales traffic",
        rf"{_ABSENT}|\bsingle\b|\bone\b",
        r"queue|buffer|load[- ]balanc|scal(?:e|ing)|capacity|instance|absorb",
    ),
    # Narrow: skips findings tied to a named (capitalized) component.
    "claims_no_queue": (
        rf"{_ABSENT}(?:\W+\w+){{0,5}}\W+(?:async\w*|queues?|event[- ](?:driven|stream\w*)|decoupl\w*)\b",
        r"^(?!.*(?:circular|\bcycl|dead[- ]letter))",
        r"^(?!.*\b(?:at|between|for|from|in|to) (?:the )?(?-i:[A-Z]))",
    ),
    "missing_cache": (
        rf"{_ABSENT}(?! flow)(?:\W+\w+){{0,4}}\W+(?:cach\w*|cdn)\b(?!['’])|"
        r"\b(?:cach\w*|cdn) (?:is|are) (?:not|missing|absent)\b",
    ),
    "missing_autoscaling": (
        rf"{_ABSENT}|{_ALWAYS_ON}",
        rf"auto-?\s?scal|serverless|{_ALWAYS_ON}",
    ),
    "redundant_databases": (
        r"\b(?:multiple|redundant|duplicate|separate|several|two|three)\b|\bsame (?:\w+ )?rows\b",
        _DATABASE,
    ),
    "missing_load_balancer": (
        _ABSENT,
        r"load[- ]balanc(?!ing path)",
    ),
    "missing_multi_region": (
        rf"{_ABSENT}|\bsingle\b",
        r"\bregion|disaster recovery",
        # Skips one-way copying between regions that both exist.
        r"^(?!.*\b(?:both regions|replication is shown only from))",
    ),
    # For designs that already use several zones.
    "single_zone": (
        r"\bsingle\b|\bone\b|\bsame\b|\bonly\b",
        r"\bzones?\b|\bazs?\b",
    ),
    "missing_fault_isolation": (
        _ABSENT,
        r"circuit[- ]breaker|\bretr(?:y|ies)\b|timeout|bulkhead|fault[- ]isolation",
        _NOT_REPEATS,
    ),
    # Narrow: for designs with timeouts and retries but no circuit breaker.
    "missing_timeouts_or_retries": (
        _ABSENT,
        r"\bretr(?:y|ies)\b|timeout|fault[- ]isolation",
        _NOT_REPEATS,
    ),
    "missing_health_checks": (
        _ABSENT,
        r"health[- ]?check|readiness|liveness|\bprobes?\b",
        r"^(?!.*\b(?:has|have|expose) health[- ]?checks?\b)",
    ),
    "circular_dependency": (
        r"circular|\bcycl(?:e|es|ic|ical)\b|depend(?:s|encies|ency)? on each other",
    ),
    "shared_database": (
        rf"{_DATABASE}|aurora|\bstores?\b",
        r"\bshared?\b|\bboth\b|same|(?:multiple|two|several) (?:services|writers)|ownership",
    ),
    "missing_backup": (_ABSENT, r"\bback-?ups?\b|\brestor"),
    "backup_weakness": (
        r"\bback-?ups?\b|\btapes?\b|\brestor",
        rf"{_ABSENT}|never|untested|same (?:room|site|location)|on-?site|off-?site",
    ),
    "analytics_on_transactional_store": (
        r"report|analytic|dashboard|\bquer(?:y|ies)\b",
        r"transactional|oltp|operational|production|orders database|source database",
    ),
    "no_raw_copy": (r"\braw\b|source data|staging", rf"{_ABSENT}|empt|discard|delet"),
    "full_reload": (
        r"re-?load|full (?:load|extract|refresh)|all history|entire history|incremental",
    ),
    "duplicate_side_effects": (
        r"idempoten|duplicat|\btwice\b|double[- ]?(?:count|charg|send|spend|debit|transfer)",
    ),
    "training_serving_skew": (
        r"\btrain|offline|\bsql\b",
        r"serving|scoring|online|inference|\bjava\b|\bskew",
        r"\bskew|differ|mismatch|inconsisten|diverg|duplicat|two implementations|separate",
    ),
    "no_model_rollback": (
        r"\bmodel",
        r"roll-?\s?back|version|registry|overwrit|without (?:an )?evaluation|"
        r"no evaluation",
    ),
    "not_reproducible": (
        r"version|reproduc|manual|by hand|notebook|overwrit|repeatable|automat",
    ),
    "personal_data_exposed": (
        r"personal|customer|\bpii\b|sensitive|payment history|\bcsv\b",
        r"e-?mail|unprotected|unencrypted|expos|access|laptop|plain|shared?\b",
    ),
    "ignores_document_permissions": (
        r"permission|access control|authoriz|entitle|\bacls?\b|cannot open|not allowed",
        r"document|retriev|sharepoint|search|vector|chunk",
    ),
    "single_model_provider": (
        r"\bllm\b|\bmodel\b|\bprovider\b",
        rf"{_ABSENT}|\bsingle\b|\bsole\b|\bone\b|\bonly\b",
        r"fallback|alternative|redundan|failover|backup|single|\bsole\b|\bone\b|\bonly\b",
    ),
    "prompt_injection": (
        r"prompt[- ]injection|(?:untrusted|public|external|malicious|web)\b.*"
        r"\b(?:model|context|prompt|llm|agent|instructions)",
    ),
    "unsandboxed_tools": (
        r"\bshell\b|\btools?\b|command|build host",
        r"\broot\b|sandbox|isolat|privileg|arbitrary|any command|unrestricted|shared",
    ),
    "unbounded_agent_loop": (
        r"\bloop|\bagents?\b|\biterat|\brun\b",
        r"limit|unbounded|budget|endless|infinite|indefinite|runaway|stop condition|"
        r"\bcap\b|forever|terminat",
    ),
    "no_human_approval": (r"approv|human|confirmation|sign-?off|review gate",),
    "sync_conflicts": (r"conflict|last[- ](?:write|upload)|overwrit|silently replac|lost update",),
    "secret_in_client": (
        r"\bkeys?\b|secret|credential",
        r"\bapp\b|client|embed|hard-?coded|bundle|device|phone",
    ),
    "shared_credentials": (
        r"password|credential|secret",
        r"\bshare|\bsame\b|\bone\b|\bsingle\b|printed|publish",
    ),
    "broker_not_redundant": (
        r"broker|mosquitto|mqtt",
        r"\bsingle\b|\bone\b|redundan|failover|standby|cluster",
    ),
    "no_local_buffer": (
        r"buffer|\b(?:stor|keep|sav)\w* (?:\w+ ){0,2}locally|local(?:ly)? (?:copy|stor|queue|persist)|store[- ]and[- ]forward|"
        r"readings? (?:are|is|will be|may be|can be) lost|data loss|lost when|los(?:e|es|ing) readings",
    ),
    "shared_storage_failure": (
        r"storage array|\bsan\b|shared storage|same storage",
    ),
    "manual_failover": (
        r"manual|by hand|four hours|\b4 hours|administrator",
        r"fail-?over|standby|switch|promot|recover",
    ),
    "single_site": (
        r"\bsingle\b|\bone\b|\bsame\b|second|secondary",
        r"\bsite\b|server room|data ?cent(?:er|re)|campus|location|\broom\b",
    ),
    "single_site_link": (
        r"\bvpn\b|tunnel|\blink\b",
        rf"{_ABSENT}|\bsingle\b|\bone\b|\bonly\b|\bsole\b",
    ),
}


def matches_topic(issue: str, topic: str) -> bool:
    return all(re.search(p, issue, re.IGNORECASE) for p in TOPICS[topic])
