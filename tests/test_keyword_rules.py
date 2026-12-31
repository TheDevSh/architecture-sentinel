import unittest

from app.agents.availability_agent import AvailabilityAgent
from app.agents.design_agent import DesignAgent
from app.agents.resiliency_agent import ResiliencyAgent
from app.agents.security_agent import SecurityAgent
from app.models.design_review import DesignReviewRequest, DesignReviewResponse
from app.services.diagram_facts import read_diagram_facts

DIAGRAM = "Client -> Web App -> Orders Database"


SPECIALISTS = {
    "design": DesignAgent(),
    "security": SecurityAgent(),
    "availability": AvailabilityAgent(),
    "resiliency": ResiliencyAgent(),
}
# Plain statements of a problem.
PROBLEMS = [
    ("security", "Authentication", "The API has no login."),
    ("security", "Authentication", "Authentication is currently turned off."),
    ("security", "Authentication", "Authentication isn't set up yet."),
    ("security", "Authentication", "We don't have any authentication."),
    ("security", "Encryption", "Data is not encrypted."),
    ("security", "Encryption", "HTTPS is disabled for internal calls."),
    ("security", "Encryption", "The services don't use TLS."),
    ("security", "Encryption", "No authentication or encryption is in place."),
    ("security", "Authentication", "No authentication or encryption is in place."),
    ("security", "Database exposure", "The database is publicly accessible."),
    ("availability", "Load balancing", "There isn't a load balancer."),
    ("availability", "Database failover", "The database has no replicas."),
    ("availability", "Database failover", "Orders Database runs on one server."),
    ("availability", "Region or site loss", "We deploy to a single region."),
    ("resiliency", "Fault isolation", "Timeouts are not configured."),
    ("resiliency", "Health checks", "Health checks are missing."),
    ("resiliency", "Waiting for slow work", "Customers wait for the receipt."),
    ("security", "Encryption", "TLS is not enabled."),
    ("security", "Authentication", "Authentication is disabled."),
    ("resiliency", "Health checks", "Health checks are not configured."),
    ("availability", "Load balancing", "The load balancer has not been set up yet."),
    ("security", "Encryption", "There is no TLS between the load balancer and the app."),
    ("security", "Authentication", "There is no\nauthentication."),
    ("security", "Encryption", "It isn’t encrypted. It doesn’t use TLS"),
    ("availability", "Region or site loss", "Single-region deployment"),
    ("availability", "Database failover", "single-instance database"),
    ("availability", "Database failover", "orders_db is a single instance"),
    ("security", "Encryption", "TLS terminates at the gateway and traffic behind it is plain HTTP."),
    ("security", "Database exposure", "The database listens on a public IP for the BI team."),
    ("resiliency", "Fault isolation", "There are no timeouts, retries, or circuit breakers."),
    ("resiliency", "Waiting for slow work", "Users wait until the email is sent."),
]
# Good designs, plans, and statements about something else.
NOT_PROBLEMS = [
    ("resiliency", "Waiting for slow work", "Every call is blocking HTTP."),
    ("resiliency", "Waiting for slow work", "Checkout waits for the payment result."),
    ("security", "Authentication", "Every user logs in with Okta."),
    ("security", "Authentication", "Unauthenticated requests are rejected."),
    ("security", "Authentication", "Nobody can reach the API without signing in."),
    ("security", "Encryption", "Plain HTTP is redirected to HTTPS."),
    ("security", "Encryption", "We never send data without encryption."),
    ("security", "Encryption", "All traffic uses TLS 1.3."),
    ("security", "Database exposure", "The database can't be reached from a public IP."),
    ("security", "Database exposure", "The database sits in a private subnet."),
    ("availability", "Load balancing", "No requests bypass the load balancer."),
    ("availability", "Load balancing", "An ALB spreads traffic over three instances."),
    ("availability", "Database failover", "Failover takes no manual work."),
    ("availability", "Database failover", "The cache is a single node, but the database has two replicas."),
    ("availability", "Region or site loss", "If one region goes down, the other takes over."),
    ("resiliency", "Fault isolation", "No call runs longer than its timeout."),
    ("resiliency", "Fault isolation", "Calls retry twice with backoff."),
    ("resiliency", "Health checks", "Traffic never goes to pods that fail health checks."),
    ("resiliency", "Waiting for slow work", "The database commits synchronously to its standby."),
    ("security", "Authentication", "We plan to add authentication later."),
    ("security", "Encryption", "TLS is still on the to-do list."),
    ("security", "Authentication", "Admins have no MFA."),
    ("availability", "Load balancing", "We should add a load balancer."),
    ("availability", "Load balancing", "There is no API gateway."),
    ("resiliency", "Health checks", "Health checks will be added next month."),
    ("security", "Encryption", "Users cannot connect without TLS."),
    ("security", "Authentication", "The API is not reachable without authentication."),
    ("availability", "Load balancing", "There is no TLS between the load balancer and the app."),
    ("availability", "Database failover", "No data loss during failover."),
    ("security", "Database exposure", "Database traffic never leaves the VPC."),
    ("availability", "Database failover", "The app runs on a single server and the database has a standby."),
    ("resiliency", "Waiting for slow work", "PostgreSQL uses synchronous replication to a standby."),
    ("availability", "Region or site loss", "API runs in one region with failover to a second region."),
    ("security", "Authentication", "Anonymous users get read access, everyone else signs in with SSO."),
    ("security", "Authentication", "Auth: TBD"),
    ("security", "Encryption", "HTTPS everywhere"),
    ("security", "Database exposure", "Only the API can reach the database, which has no public IP."),
    ("security", "Database exposure", "The database used to be publicly accessible, now it is private."),
    ("availability", "Database failover", "A single node cache sits in front of a replicated database."),
    ("availability", "Region or site loss", "The team is in a single site but the system is multi-region."),
    ("resiliency", "Health checks", "Pods expose liveness and readiness probes."),
]


def review(agent, context: str = "", diagram: str = DIAGRAM) -> DesignReviewResponse:
    return agent._rule_based_review(
        DesignReviewRequest(diagram_text=diagram, context=context)
    )


class KeywordRulesTests(unittest.TestCase):
    def test_silence_is_not_a_finding(self) -> None:
        for agent in (DesignAgent(), SecurityAgent(), AvailabilityAgent(), ResiliencyAgent()):
            with self.subTest(agent=type(agent).__name__):
                result = review(agent)
                self.assertEqual(result.findings, [])
                self.assertIsNone(result.score)
                self.assertEqual(
                    {check.result for check in result.overview.checks}, {"not_assessed"}
                )

    def test_stated_problems_are_found(self) -> None:
        cases = [
            (SecurityAgent(), "There is no authentication.", "SEC-01"),
            (SecurityAgent(), "Traffic is unencrypted.", "SEC-05"),
            (SecurityAgent(), "The database has a public IP.", "SEC-03"),
            (AvailabilityAgent(), "It runs without a load balancer.", "AVL-02"),
            (AvailabilityAgent(), "The database is a single instance.", "AVL-03"),
            (AvailabilityAgent(), "Everything is in a single region.", "AVL-05"),
            (ResiliencyAgent(), "Calls have no timeout.", "RES-01"),
            (ResiliencyAgent(), "There are no health checks.", "RES-06"),
            (DesignAgent(), "Users wait for the email.", "DES-06"),
        ]
        for agent, context, standard in cases:
            with self.subTest(context=context):
                findings = review(agent, context).findings
                self.assertEqual([f.standards for f in findings], [[standard]])

    def test_handled_or_denied_problems_are_not_findings(self) -> None:
        cases = [
            (SecurityAgent(), "Users sign in with Okta. Nothing is sent without TLS."),
            (SecurityAgent(), "The database does not have a public IP."),
            (SecurityAgent(), "The database is not publicly reachable."),
            (AvailabilityAgent(), "HAProxy spreads traffic. No downtime with replicas."),
            (AvailabilityAgent(), "The database is not a single instance."),
            (ResiliencyAgent(), "Calls use timeouts and retries. Pods have probes."),
            (DesignAgent(), "There are no blocking calls."),
        ]
        for agent, context in cases:
            with self.subTest(context=context):
                self.assertEqual(review(agent, context).findings, [])


    def result(self, specialist: str, area: str, context: str) -> str:
        checks = review(SPECIALISTS[specialist], context).overview.checks
        return next(check.result for check in checks if check.area == area)

    def test_plain_problems_in_many_wordings(self) -> None:
        for specialist, area, context in PROBLEMS:
            with self.subTest(area=area, context=context):
                self.assertEqual(self.result(specialist, area, context), "issue_found")

    def test_other_wordings_are_never_reported_as_problems(self) -> None:
        for specialist, area, context in NOT_PROBLEMS:
            with self.subTest(area=area, context=context):
                self.assertNotEqual(self.result(specialist, area, context), "issue_found")

    def test_rules_never_claim_that_something_is_fine(self) -> None:
        result = review(SecurityAgent(), "All traffic uses TLS. We dropped OAuth.")
        self.assertIsNone(result.score)
        self.assertEqual(
            {check.area: check.result for check in result.overview.checks},
            {
                "Authentication": "mentioned",
                "Encryption": "mentioned",
                "Database exposure": "not_assessed",
            },
        )


class UnconnectedComponentTests(unittest.TestCase):
    def test_boxes_without_lines_are_listed(self) -> None:
        diagrams = {
            "mermaid": "flowchart LR\n  A[Api] --> B[(Store)]\n  C[Audit Log]",
            "c4": 'C4Container\n Container(a, "Api")\n Container(b, "Store")\n'
            ' Container(c, "Audit Log")\n Rel(a, b, "uses")',
            "plantuml": "@startuml\n[Api] --> [Store]\n[Audit Log]\n@enduml",
            "graphviz": 'digraph G {\n node [shape=box];\n Api -> Store;\n "Audit Log";\n}',
        }
        for name, text in diagrams.items():
            with self.subTest(name=name):
                facts = read_diagram_facts(text)
                self.assertEqual(facts.components, ["Api", "Store", "Audit Log"])
                self.assertEqual(facts.connection_count, 1)

    def test_labels_with_an_ampersand_and_bare_aliases(self) -> None:
        facts = read_diagram_facts("flowchart LR\n A & B --> C[Search & Rank]\n D[P & L]")
        self.assertEqual(facts.components, ["A", "Search & Rank", "B", "P & L"])
        facts = read_diagram_facts(
            "@startuml\ncomponent Api as A\ndatabase Store as S\nA --> S\n@enduml"
        )
        self.assertEqual(facts.components, ["Api", "Store"])


if __name__ == "__main__":
    unittest.main()
