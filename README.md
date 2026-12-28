# Architecture Sentinel
Multi-Agent Architecture Review

## Objective

Arch Sentinel helps developers get a first-pass review of a system design. It accepts pasted diagram text, an image, or both, and validates the input before running specialist reviews for design, security, cost, availability, and resiliency. Each review returns a score, findings, and recommendations.

The project also demonstrates multi-agent design: LangChain handles individual model calls, LangGraph runs specialists in parallel for a full review, and rule-based fallbacks let the app run without an LLM. The results are a starting point for human review.

## Repo Structure

```text
arch-sentinel/
├── .agents/skills/             repository review and documentation skills
├── .cursor/rules/              project-specific editor guidance
├── app/
│   ├── agents/                 specialist agents, scoring, LangGraph orchestrator
│   ├── api/
│   │   └── routes/             home, health, and review endpoints
│   ├── models/                 request, response, and LLM output schemas
│   ├── prompts/                review and validation prompts
│   ├── services/               LLM client, image parsing, validate-or-422 gate
│   ├── validators/             format gate, rule-based checks, optional LLM validator
│   ├── config.py               environment settings and LLM flags
│   └── main.py                 FastAPI entry point and static UI hosting
├── frontend/                   demo UI (index.html, app.js, styles.css)
├── images/                     UI screenshots and screencast
├── tests/                      format-gate tests
├── .env.example               example environment settings
├── .gitignore
├── .python-version
├── AGENTS.md                   contributor guide
├── Arch-Sentinel-Flow.md       current runtime workflow
├── LICENSE
├── QnA.md                      design rationale
├── README.md
└── pyproject.toml              project metadata and dependencies
```

## Flow
```mermaid
flowchart LR
    API[FastAPI endpoint] --> ORCH[Orchestrator graph]
    ORCH --> SEC[Security agent]
    ORCH --> COST[Cost agent]
    ORCH --> DES[Design agent]
    ORCH --> AVAIL[Availability agent]
    ORCH --> RESL[Resiliency Agent]
    SEC --> AGG[Aggregator node]
    COST --> AGG
    DES --> AGG
    AVAIL --> AGG
    RESL --> AGG
    AGG --> RESP[Combined review response]
```

- State — shared object passed between nodes (diagram text, context, each agent's results).
- Nodes — each agent is one node; it reads state, runs its logic, writes back findings.
- Edges — define order: fan-out to agents in parallel, then fan-in to an aggregator.
- Aggregator — merges findings, computes an overall score, builds the final summary.


## Key Libraries Used
- LangGraph - Orchestrates parallel agents + aggregation results from each agent.
- LangChain - Powers LLM reasoning inside each specialist agent

## LLM setup (optional)
The review agents use LangChain + OpenAI when credentials are configured.
Without an API key, they fall back to rule-based checks.

Image parsing and the optional LLM diagram validator also require `OPENAI_API_KEY`
for the vision-LLM path. Without an API key, uploaded images are parsed with
**local OCR** (`rapidocr-onnxruntime`) instead.

```bash
cp .env.example .env
# add your OPENAI_API_KEY to .env
# optional: USE_LLM_VALIDATOR=true
```

## Validation gate

Before specialist agents run, every review request goes through:

1. **Format gate** (when `diagram_text` is provided) — pasted text must be Mermaid flowchart/C4, PlantUML, Graphviz DOT, or arrow notation such as `Client -> API Gateway -> Service`
2. **Image parsing** (if `diagram_image_base64` is provided) — vision LLM extracts architecture text. Image-only uploads skip the text format gate.
3. **Rule-based validator** (always) — checks for architecture keywords, relationships, and rejects code-like input
4. **LLM validator** (optional) — set `use_llm_validator: true` on the request, or `USE_LLM_VALIDATOR=true` in `.env`

Invalid diagrams return HTTP `422` and specialist LLMs are not called.

## Project Run

```bash
uv sync
uv run uvicorn app.main:app --reload
```

Open the UI at `http://localhost:8000`.

The API also runs at `http://localhost:8000`. Interactive OpenAPI documentation is available at `http://localhost:8000/docs`.

## UI

The frontend at `/` lets you:

- Paste architecture diagram text in Mermaid, PlantUML, Graphviz DOT, or arrow notation
- Upload a diagram image
- Choose review type (`full`, `design`, `security`, `cost`)
- Choose review depth (`basic`, `standard`, `deep`)
- Optionally enable the LLM diagram validator
- View scores and findings returned by the API

## API examples

### Home

```bash
curl http://localhost:8000/api/
```

### Health check

```bash
curl http://localhost:8000/health/
```

### Review API status

```bash
curl http://localhost:8000/api/v1/reviews/
```

### Design review

```bash
curl -X POST http://localhost:8000/api/v1/reviews/design \
  -H "Content-Type: application/json" \
  -d '{
    "diagram_text": "Client -> API Gateway -> Order Service -> PostgreSQL",
    "context": "Public e-commerce API with traffic spikes during sales.",
    "review_depth": "standard"
  }'
```

### Cost review

```bash
curl -X POST http://localhost:8000/api/v1/reviews/cost \
  -H "Content-Type: application/json" \
  -d '{
    "diagram_text": "Client -> API Gateway -> Order Service -> PostgreSQL",
    "context": "The service runs continuously but traffic varies throughout the day.",
    "review_depth": "standard"
  }'
```

### Security review

```bash
curl -X POST http://localhost:8000/api/v1/reviews/security \
  -H "Content-Type: application/json" \
  -d '{
    "diagram_text": "Internet -> API Gateway -> Order Service -> PostgreSQL",
    "context": "The API processes customer and payment information.",
    "review_depth": "standard"
  }'
```

### Full architecture review

Runs validation first, then the design, security, cost, availability, and resiliency agents through the LangGraph orchestrator.

```bash
curl -X POST http://localhost:8000/api/v1/reviews/full \
  -H "Content-Type: application/json" \
  -d '{
    "diagram_text": "Client -> API Gateway -> Auth Service -> Order Service -> PostgreSQL. Order Service calls Payment Service synchronously.",
    "context": "Public e-commerce checkout API with high traffic during sales.",
    "review_depth": "standard",
    "use_llm_validator": false
  }'
```

### Reject non-architecture input

```bash
curl -X POST http://localhost:8000/api/v1/reviews/full \
  -H "Content-Type: application/json" \
  -d '{
    "diagram_text": "def hello(): print(\"world\")",
    "review_depth": "basic"
  }'
```

### Review with optional LLM validator

```bash
curl -X POST http://localhost:8000/api/v1/reviews/full \
  -H "Content-Type: application/json" \
  -d '{
    "diagram_text": "Client -> API Gateway -> Order Service -> PostgreSQL",
    "context": "Checkout flow",
    "review_depth": "standard",
    "use_llm_validator": true
  }'
```

### Mermaid review

```bash
curl -X POST http://localhost:8000/api/v1/reviews/full \
  -H "Content-Type: application/json" \
  -d '{
    "diagram_text": "flowchart LR\n  Client --> APIGateway[API Gateway]\n  APIGateway --> OrderService[Order Service]\n  OrderService --> PostgreSQL",
    "context": "Public e-commerce checkout API",
    "review_depth": "standard"
  }'
```

### Review from a diagram image (base64)

```bash
# Encode a local PNG/JPEG first:
# IMAGE_B64=$(base64 -w0 architecture.png)

curl -X POST http://localhost:8000/api/v1/reviews/full \
  -H "Content-Type: application/json" \
  -d "{
    \"diagram_image_base64\": \"${IMAGE_B64}\",
    \"diagram_image_media_type\": \"image/png\",
    \"context\": \"Public e-commerce checkout API\",
    \"review_depth\": \"standard\",
    \"use_llm_validator\": true
  }"
```

You can also send both `diagram_text` and `diagram_image_base64`; the image extraction is appended to the text.

Valid `review_depth` values are `basic`, `standard`, and `deep`.
