"""Examples kept apart from evals/datasets, to check the gate is not tuned to it."""

import unittest
from unittest.mock import patch

from app import config
from app.models.design_review import DesignReviewRequest
from app.validators.pipeline import DiagramValidationPipeline
from app.validators.rule_based import RuleBasedDiagramValidator

ACCEPTED = {
    "analyst workflow": "Survey CSV -> Pandas script -> Regression model -> Tableau dashboard",
    "elt": "Salesforce -> Fivetran -> BigQuery -> dbt models -> Looker",
    "ml serving": "flowchart LR\n  A[Feature pipeline] --> B[(Redis feature store)]\n  B --> C[Fraud model server]",
    "rag": "@startuml\n[Chat UI] --> [Orchestrator]\n[Orchestrator] --> [Pinecone index]\n[Orchestrator] --> [OpenAI API]\n@enduml",
    "mobile": "Android app -> GraphQL server -> MongoDB",
    "on premise": "digraph G { \"Citrix users\" -> \"HAProxy\"; \"HAProxy\" -> \"Tomcat cluster\"; \"Tomcat cluster\" -> \"Oracle RAC\"; }",
    "iot": "Temperature sensors -> MQTT broker -> Stream processor -> InfluxDB",
    "services only": "Web client -> Ordering Service -> Shipping Service -> Invoice Service",
    "saas data stack": "Shopify -> Airbyte -> ClickHouse -> Metabase",
    "modern web": "Next.js -> Kong -> Spring Boot -> PlanetScale",
    "directory": "Entra ID -> Active Directory -> Intranet portal",
    "camel case": "flowchart TD\n  WebClient --> PaymentAPI\n  PaymentAPI --> LedgerDatabase",
    "import job is not code": "Nightly import job -> Staging database\nimport service -> Kafka topics",
    "node.js is not code": "Browser -> Node.js(API) -> MySQL",
    "component diagram with a class": "@startuml\nclass Config\n[Web API] --> [Orders database]\n@enduml",
}

REJECTED = {
    "substrings": "Rapid therapist -> Dbase hobby -> Clienteling albums",
    "travel": "San Francisco -> San Diego -> Los Angeles",
    "sales process": "Lead -> Client meeting -> Contract -> Signed agreement",
    "support process": "flowchart LR\n  A[Client phones help desk] --> B[Staff member logs message]\n  B --> C[Client gets letter]",
    "team chart": "flowchart TD\n  A[VP Platform] --> B[API team]\n  A --> C[Kafka team]\n  A --> D[Database engineers]",
    "restaurant": "Client books table -> Agent sends message -> Client visits store",
    "soup": "Celery -> Express oven -> Neon plate",
    "life cycle": "Egg -> Caterpillar -> Chrysalis -> Butterfly",
    "typescript": "import { api } from './api';\nexport const load = (id) => api.get(id);",
    "python types": "def load(db: Database, cache: Redis) -> Client:\n    return db.client",
    "rust": "fn connect(db: Database) -> Client {\n    db.client()\n}",
    "php": "$queue->push($message);\n$api->send($client);",
    "java": "clients.stream().map(c -> c.queue()).toList();",
    "class diagram in a package": "@startuml\npackage domain {\n  class ApiClient\n  class Database\n}\ninterface Cache\nApiClient --> Database\n@enduml",
}


class ValidationGateTests(unittest.TestCase):
    def check(self, examples: dict[str, str], expected: bool) -> None:
        for name, text in examples.items():
            with self.subTest(name=name):
                result = RuleBasedDiagramValidator().validate(
                    DesignReviewRequest(diagram_text=text)
                )
                self.assertEqual(result.is_valid, expected, result.reasons)
                # The score should never look like a pass when the diagram failed.
                self.assertEqual(result.score >= 55, expected)

    def test_accepts_many_kinds_of_system(self) -> None:
        self.check(ACCEPTED, True)

    def test_rejects_things_that_are_not_systems(self) -> None:
        self.check(REJECTED, False)

    def test_ocr_text_without_arrows(self) -> None:
        for text, expected in (
            ("Web Client\nAPI Gateway\nOrders Database", True),
            ("Web\nAgent <-> Contact\nBilling Service\nKafka\nRouter", True),
            ("Mix flour\nAdd eggs\nBake for 30 minutes", False),
        ):
            with self.subTest(text=text):
                result = RuleBasedDiagramValidator().validate(
                    DesignReviewRequest(diagram_text=text), require_format=False
                )
                self.assertEqual(result.is_valid, expected, result.reasons)


class LooseInputTests(unittest.TestCase):
    def test_code_and_other_diagram_types_are_rejected_as_image_text(self) -> None:
        texts = (
            REJECTED["typescript"],
            "const api = (gateway) => { queue.send(gateway) }\nconst db = database.open()",
            "sequenceDiagram\n API->>Database: query\n Database-->>API: rows",
            "classDiagram\n Api --> Database",
        )
        for text in texts:
            with self.subTest(text=text[:30]):
                result = RuleBasedDiagramValidator().validate(
                    DesignReviewRequest(image_text=text, diagram_text=text),
                    require_format=False,
                )
                self.assertFalse(result.is_valid)

    def test_pasted_diagram_does_not_hide_bad_image_text(self) -> None:
        pasted = {
            "arrow": "Client -> API Gateway -> Orders Database",
            "mermaid": "flowchart LR\n A[Client] --> B[API Gateway] --> C[Orders Database]",
            "plantuml": "@startuml\n[Client] --> [API Gateway]\n[API Gateway] --> [Database]\n@enduml",
            "graphviz": 'digraph { "Client" -> "API Gateway" -> "Orders Database" }',
        }
        sequence = "sequenceDiagram\n API->>Database: query\n Database-->>API: rows"
        bad = {
            "javascript": "const api = (gateway) => { queue.send(gateway) }",
            "python": "import os\ndef handler(event):\n    return db.query(event)",
            "sequence": sequence,
            "fenced sequence": f"```mermaid\n{sequence}\n```",
        }
        with patch.object(config, "USE_LLM_REVIEWS", False):
            for name, diagram in pasted.items():
                good = DesignReviewRequest(
                    diagram_text=diagram, image_text="API Gateway -> Redis Cache"
                )
                with self.subTest(pasted=name, image="good"):
                    self.assertTrue(
                        DiagramValidationPipeline().prepare(good).validation.is_valid
                    )
                for kind, text in bad.items():
                    request = DesignReviewRequest(diagram_text=diagram, image_text=text)
                    with self.subTest(pasted=name, image=kind):
                        validation = DiagramValidationPipeline().prepare(request).validation
                        self.assertFalse(validation.is_valid)

    def test_unconnected_boxes_do_not_make_a_system(self) -> None:
        text = "flowchart LR\n A[Mix dough] --> B[Bake loaf]\n C[Database]\n D[API]"
        result = RuleBasedDiagramValidator().validate(DesignReviewRequest(diagram_text=text))
        self.assertFalse(result.is_valid)


if __name__ == "__main__":
    unittest.main()
