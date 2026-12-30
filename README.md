# Architecture Sentinel

Multi-Agent Architecture Review

## Objective

Arch Sentinel helps developers get a first-pass review of a system design. It accepts pasted diagram text, an image, or both, and validates the input before running specialist reviews for design, security, cost, availability, and resiliency. Each review returns a score, findings, and recommendations.

The results are a starting point for human review.

## What this project showcases

- **Multi-agent orchestration:** LangGraph runs specialist reviews in parallel and combines findings, recommendations, and scores without a second LLM pass.
- **LLM integration:** LangChain and Pydantic produce structured findings. Basic and Standard use OpenAI, while Deep uses Claude Opus.
- **Validation and fallbacks:** The app checks diagram formats and runs rule-based validation before specialist review. It can extract image text with local RapidOCR and fall back to rule-based reviews when a provider call fails.
- **Backend engineering:** FastAPI serves the API and UI, startup checks enforce required configuration, and offline tests cover validation, provider routing, and failure handling.

### Repository skills

These coding-agent skills help maintain and run the project. They’re separate from the specialist agents that review diagrams.

- [`/review-changed-files`](.agents/skills/review-changed-files/SKILL.md) — review local edits or branch diffs.
- [`/review-workflow`](.agents/skills/review-workflow/SKILL.md) — compare the documented workflow with the implementation.
- [`/update-workflow-doc`](.agents/skills/update-workflow-doc/SKILL.md) — update workflow documentation when it drifts from the code.
- [`/start-app`](.agents/skills/start-app/SKILL.md) and [`/stop-app`](.agents/skills/stop-app/SKILL.md) — start and stop the local server and verify its status.

## Repo Structure

```text
arch-sentinel/
├── .agents/skills/             repository review, docs, and local server skills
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
├── scripts/                    shared process checks for the local server scripts
├── tests/                      validation, provider routing, and startup tests
├── .env.example               example environment settings
├── .gitignore
├── .python-version
├── AGENTS.md                   contributor guide
├── Arch-Sentinel-Flow.md       current runtime workflow
├── LICENSE
├── QnA.md                      design rationale
├── README.md
├── pyproject.toml              project metadata and dependencies
├── start.sh                    start the local server in the background
└── stop.sh                     gracefully stop the local server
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

## Provider setup

Set both `OPENAI_API_KEY` and `ANTHROPIC_API_KEY` in `.env` or in the process
environment. The app refuses to start if either key is missing or blank, even
when LLM reviews are disabled. Startup checks that the keys are present
without calling either provider.

```bash
cp .env.example .env
# Fill in OPENAI_API_KEY and ANTHROPIC_API_KEY in .env.
# To enable LLM reviews, set USE_LLM_REIVEWS=true (note the spelling).
```

The UI's Review depth selector and the API's `review_depth` field choose the
model for specialist reviews, image extraction, and the optional LLM validator:

- **Basic:** OpenAI `gpt-4o-mini`.
- **Standard** (default): OpenAI `gpt-4o`.
- **Deep:** Anthropic Claude Opus 5.6 (`claude-opus-5-6`).

Override the tiers with `OPENAI_MODEL_BASIC`, `OPENAI_MODEL_STANDARD`, and
`ANTHROPIC_MODEL_DEEP`. The old `OPENAI_MODEL_DEEP` setting is no longer used.
A legacy `OPENAI_MODEL` setting applies only to Standard when
`OPENAI_MODEL_STANDARD` is unset. Choose models that support structured outputs
and, for image reviews, vision.

If LLM mode is off or the selected provider fails during a review,
reviews fall back to rules, images fall back to local OCR, and the optional LLM
validator is skipped as needed. Deep never sends requests to OpenAI.

On `/full`, Basic runs design and security; Standard and Deep run all five
specialists. Single-concern reviews always run one specialist at the selected depth.

## Validation gate

Before specialist agents run, every review request goes through:

1. **Format gate** (when `diagram_text` is provided) — pasted text must be Mermaid flowchart/C4, PlantUML, Graphviz DOT, or arrow notation such as `Client -> API Gateway -> Service`
2. **Image parsing** (if `diagram_image_base64` is provided) — the vision model or local OCR extracts architecture text. Image-only uploads skip the text format gate.
3. **Rule-based validator** (always) — checks for architecture keywords, relationships, and rejects code-like input
4. **LLM validator** (optional) — when LLM mode is enabled, set `use_llm_validator: true` on the request or `USE_LLM_VALIDATOR=true` in `.env`. If the model is unavailable, the rule-based result still applies.

Invalid diagrams return HTTP `422` and specialist LLMs are not called.

## Evaluations

`evals/` scores the validation gate and the specialists against labelled diagrams.

```bash
uv run python -m evals                       # rules only: offline, free, ignores USE_LLM_REIVEWS
uv run python -m evals --verbose             # also list findings that matched no label
uv run python -m evals --live --depth deep   # real provider calls; costs money
uv run python -m evals --live --judge        # also check each finding against the input; costs more
uv run python -m evals --judge-report report.json   # judge a saved run; only judge calls cost money
```

- **Validation accuracy:** diagrams correctly accepted or rejected.
- **Recall:** labelled issues that the specialist reported.
- **False alarms:** issues reported even though the diagram or context addresses them.
- **Unlabelled:** findings that no label covers. These need human judgment.

With `--judge`, a model from the other provider labels every finding: Claude judges
Basic and Standard, and the OpenAI Standard model judges Deep. Verdicts are
*grounded*, *omission* (the input is silent), *unsupported* (an invented fact), or
*contradicted*. The ungrounded rate counts the last two. The judge can be wrong, so
read its reasons before acting on the rate. `--judge-report` leaves the saved file
unchanged; add `--output` to keep the verdicts.

`--output report.json` saves a run for comparison. `--min-accuracy`, `--min-recall`,
`--max-false-alarms`, and `--max-ungrounded` (0 to 1) make the command exit with status 1 when missed.
A live run also fails if any call fell back to rules or skipped the LLM validator, or if a judge call failed.

Cases live in `evals/datasets/`. Findings are matched to labels by the regexes in
`evals/topics.py`, so check a surprising live miss for unusual wording first.

## Project Run

From the repository root, start or stop the local server in the background:

```bash
./start.sh
./stop.sh
```

Both scripts default to port `8000`. Pass the same port to both for a custom
instance, for example `./start.sh 8001` and `./stop.sh 8001`. The scripts use
`ss` (Linux) or `lsof` to identify the server. Startup logs are written to
`.cache/arch-sentinel/`.

To keep the server in the foreground instead:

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
