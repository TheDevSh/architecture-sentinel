"""Words that show a diagram box is part of a software system."""

import re

# Rarely used outside software, so one of these is needed for a diagram to pass.
TECHNICAL_WORDS = frozenset(
    """
    api apis gateway microservice backend frontend middleware server serverless proxy
    firewall waf cdn dns vpn vpc subnet balancer alb nlb elb ingress webhook endpoint
    http https grpc graphql rest websocket mqtt smtp sftp ftp tcp hl7
    database db sql nosql postgres postgresql mysql mariadb mongo mongodb oracle sqlserver
    mssql dynamodb cassandra cosmos firestore firebase supabase sqlite aurora rds redis
    memcached elasticache cache elasticsearch opensearch solr neo4j couchbase
    queue kafka rabbitmq sqs sns pubsub kinesis eventbridge nats activemq broker mosquitto
    s3 bucket blob minio efs nfs hdfs datastore
    lambda ec2 ecs eks aks gke fargate kubernetes k8s docker vm iis f5 nginx haproxy envoy
    traefik istio apache tomcat django flask fastapi rails laravel nodejs react angular vue
    aws azure gcp cloudfront cloudflare cloudwatch prometheus grafana datadog splunk
    auth oauth jwt sso oidc saml iam cognito keycloak okta auth0 ldap kerberos kms hsm vault
    etl elt warehouse lakehouse datalake snowflake redshift bigquery databricks teradata
    synapse spark flink hadoop hive trino presto airflow dagster dbt talend informatica
    fivetran clickstream csv parquet avro olap oltp tableau powerbi looker sap crm erp
    jupyter mlflow sagemaker vertex kubeflow tensorflow pytorch sklearn gpu inference
    llm gpt openai anthropic embedding embeddings retriever rag vectordb pinecone weaviate
    pgvector faiss chatbot mcp
    ios android bff apns fcm sdk webapp iot plc scada mainframe hypervisor vmware esxi
    clickhouse duckdb influxdb planetscale dremio airbyte debezium metabase qlik
    matillion prefect cockroachdb tidb yugabyte scylladb
    redpanda sidekiq camunda zookeeper zuul
    vercel netlify heroku apigee akamai fastly js nextjs nuxt svelte golang dotnet php
    wordpress drupal shopify magento contentful
    entra cyberark zscaler crowdstrike pagerduty newrelic dynatrace opentelemetry
    langchain langgraph llamaindex milvus qdrant chromadb ollama vllm huggingface
    salesforce hubspot zendesk netsuite workday servicenow marketo mixpanel
    github gitlab jenkins cicd terraform sendgrid twilio stripe
    """.split()
)

# Common in systems but also in ordinary English, so these only count alongside one above.
GENERAL_WORDS = frozenset(
    """
    client user browser service app application website web mobile portal page dashboard
    worker job scheduler cron script processor engine pipeline stream event message
    notification store storage table file dataset data report notebook spreadsheet export
    model feature training scoring registry prediction agent bot tool search index vector
    node cluster container region zone cloud network router switch rack san device sensor
    controller edge platform system session token identity log metric monitoring beam
    iceberg glue bi
    athena druid pinot superset neon segment pulsar celery temporal kong caddy express
    spring consul nomad sentry bedrock claude gemini chroma ray amplitude braze
    """.split()
)

TECHNICAL_PHRASES = (
    "active directory",
    "app engine",
    "cloud run",
    "event hub",
    "hugging face",
    "new relic",
    "ruby on rails",
    "service bus",
    "spring boot",
)

# A box named for people is not a system part, as in "Database team" or "Service desk".
_PEOPLE_RE = re.compile(
    r"\b(?:teams?|departments?|desk|staff|executive|officer|engineers?|engineering|"
    r"meeting|interview)\b",
    re.IGNORECASE,
)
# Names such as "Booking Service", where the last word says what kind of part it is.
_NAMED_PART_RE = re.compile(
    r"\w[\s_-]?(?:service|app|application|worker|scheduler|processor|engine|platform)$",
    re.IGNORECASE,
)
_CAMEL_RE = re.compile(r"[A-Z]+(?=[A-Z][a-z])|[A-Z]?[a-z]+|[A-Z]+")


def _words(name: str) -> set[str]:
    """Split a name into lowercase words, including CamelCase and plurals."""
    words: set[str] = set()
    for raw in re.findall(r"[A-Za-z0-9]+", name):
        words.add(raw.lower())
        words.update(part.lower() for part in _CAMEL_RE.findall(raw))
    return words | {word[:-1] for word in words if len(word) > 3 and word.endswith("s")}


def looks_like_system(names: list[str]) -> bool:
    """Need two system parts with a technical one, or a chain of named services."""
    kinds = {name: recognize(name) for name in names}
    parts = [name for name, kind in kinds.items() if kind]
    named = [name for name in parts if _NAMED_PART_RE.search(name)]
    if "technical" in kinds.values():
        return len(parts) >= 2
    return len(parts) >= 3 and len(named) >= 2


def recognize(name: str) -> str | None:
    """Return "technical", "general", or None for a box name."""
    if _PEOPLE_RE.search(name):
        return None
    words = _words(name)
    if words & TECHNICAL_WORDS or any(p in name.lower() for p in TECHNICAL_PHRASES):
        return "technical"
    return "general" if words & GENERAL_WORDS else None
