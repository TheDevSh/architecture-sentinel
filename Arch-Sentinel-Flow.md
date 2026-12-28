# Arch Sentinel Architecture

Arch Sentinel is a learning and demo service that reviews high-level system architecture. A client sends diagram text, a diagram image, or both. The service validates that the input looks like architecture, then runs one specialist agent or a LangGraph full review and returns scored findings.

This document describes the **current** runtime workflow, supported inputs, and produced outputs.

## Purpose

The service helps a user inspect an architecture for design, security, cost, availability, and resiliency issues.

It is also a teaching app for agentic design:

- **LangChain** handles one agent's prompt, model call, and structured output.
- **LangGraph** handles full-review orchestration: fan-out, shared state, and aggregation.
- **Rule-based checks** run before expensive LLM calls.
- Each specialist can fall back to keyword review when the LLM path is unavailable.

Treat LLM findings as a first-pass review aid. Human review is still required for security-critical systems.

## System context

```mermaid
flowchart LR
    User[User or API client]
    UI[Demo UI at /]
    API[FastAPI app]
    Prep[review_prep.prepare_or_reject]
    Agents[Specialist agents]
    Graph[LangGraph orchestrator]
    LLM[OpenAI or Anthropic via LangChain]
    OCR[Local OCR]

    User --> UI
    User --> API
    UI --> API
    API --> Prep
    Prep --> OCR
    Prep --> LLM
    Prep --> Agents
    Prep --> Graph
    Agents --> LLM
    Graph --> Agents
    Agents --> API
    Graph --> API
    API --> User
```

FastAPI serves both the JSON API and the static UI. There is no database, authentication layer, or background worker. Review state lives only for the duration of a request.

## End-to-end workflow

Every review request follows the same gate: parse, validate, then review. Specialist agents never run on unvalidated input.

```mermaid
flowchart TD
    Start[POST /api/v1/reviews/...] --> Schema{DesignReviewRequest valid?}
    Schema -->|No| E422a[HTTP 422 schema error]
    Schema -->|Yes| TextFmt{diagram_text present?}
    TextFmt -->|Yes| Format{Supported diagram format?}
    Format -->|No| E422b[HTTP 422 validation payload]
    Format -->|Yes| Image{diagram_image_base64 present?}
    TextFmt -->|No| Image
    Image -->|Yes| Parse[Extract text from image]
    Image -->|No| Combine[Use diagram_text]
    Parse --> Combine2[Combine pasted text and image text]
    Combine --> Rules[Rule-based diagram validator]
    Combine2 --> Rules
    Rules -->|Fail| E422b[HTTP 422 validation payload]
    Rules -->|Pass| LLMVal{LLM validator requested and available?}
    LLMVal -->|Yes| Semantic[LLM diagram validator]
    LLMVal -->|No| Route
    Semantic -->|Fail| E422b
    Semantic -->|Pass| Route{Which endpoint?}
    Route -->|/design /cost /security| One[Single specialist agent]
    Route -->|/full| Full[LangGraph orchestrator]
    One --> Out1[DesignReviewResponse]
    Full --> Out2[ArchitectureReviewResponse]
```

### Step details

1. The UI or an API client posts JSON to a review endpoint.
2. Pydantic validates `DesignReviewRequest`. At least one of `diagram_text` or `diagram_image_base64` is required.
3. If `diagram_text` is present, it must be Mermaid flowchart/C4, PlantUML, Graphviz DOT, or arrow notation. Unsupported text is rejected before image parsing.
4. If an image is present, `app/services/image_parser.py` extracts text. When both text and image are sent, the image text is appended under a `[From image]` marker. Image-only uploads skip the text format gate.
5. `DiagramValidationPipeline` always runs `RuleBasedDiagramValidator`.
6. The optional LLM validator runs only when the rule-based check passed **and** `use_llm_validator` or `USE_LLM_VALIDATOR` is true.
7. Invalid diagrams return HTTP `422`. Specialist agents are not called.
8. `/design`, `/cost`, and `/security` call one agent. `/full` goes through `ReviewOrchestrator`.
9. The API returns JSON. The UI renders scores, findings, and recommendations after escaping API text.

## Input preparation and validation

```mermaid
flowchart TD
    Req[DesignReviewRequest] --> Strip[Strip diagram_text]
    Strip --> HasText{Pasted text present?}
    HasText -->|Yes| Fmt[Detect Mermaid / PlantUML / Graphviz / arrow]
    Fmt -->|Unsupported| Reject
    Fmt -->|Supported| HasImg{Image present?}
    HasText -->|No| HasImg
    HasImg -->|Yes| Decode[Decode base64 or data URL]
    Decode --> Vision{llm_enabled?}
    Vision -->|Yes| VLLM[Vision LLM extraction]
    VLLM -->|Success| Text[diagram_text]
    VLLM -->|Failure| OCR[RapidOCR + Pillow]
    Vision -->|No| OCR
    OCR --> Text
    HasImg -->|No| Text
    Text --> RB[RuleBasedDiagramValidator]
    RB --> Pass{score >= 55 and >= 2 keywords?}
    Pass -->|No| Reject[is_valid = false]
    Pass -->|Yes| WantLLM{use_llm_validator?}
    WantLLM -->|No| Accept[PreparedReviewInput]
    WantLLM -->|Yes| Avail{LLM validator available?}
    Avail -->|No| Note[Keep rule-based result and add reason]
    Avail -->|Yes| LV[LLMDiagramValidator]
    LV -->|LLM failure| Note
    Note --> Accept
    LV --> Merge[AND validity, min score, merge reasons]
    Merge --> Accept
```

### Diagram format gate

When `diagram_text` is provided, `app/validators/formats.py` accepts only:

| Format | How it is recognized |
|---|---|
| Mermaid | `flowchart`, `graph`, `C4Context`/`C4Container`/`C4Component`/`C4Dynamic`/`C4Deployment`, or `architecture-beta`, with at least one relationship |
| PlantUML | `@startuml` ... `@enduml` with component relationships; class diagrams are rejected |
| Graphviz DOT | `digraph`/`graph` with a `{ ... }` body and edges |
| Arrow notation | Lines such as `Client -> API Gateway -> Order Service` |

Markdown fences such as ```` ```mermaid ```` are unwrapped. Sequence, class, pie, and other non-architecture Mermaid types are rejected. Image-only OCR/vision text skips this gate and still goes through the architecture checks.

### Rule-based validator

`RuleBasedDiagramValidator` starts at score 100 and subtracts points for:

| Check | Effect |
|---|---|
| Text shorter than 20 characters | −40 |
| Fewer than 2 architecture keywords | −30 |
| No relationship markers such as `->`, `calls`, `connects` | −20 |
| Source-code patterns such as `def`, `class`, `import` | −35 |
| Low-level UML wording such as `class diagram` or `uml sequence` | −25 |

The diagram passes only when the score is at least **55** and at least **2** architecture keywords are present.

### Image parsing

Images arrive as base64 JSON. A `data:image/...;base64,` prefix is accepted.

| Condition | Parser |
|---|---|
| `llm_enabled(review_depth)` is true | Vision LLM first; OCR if the vision call fails |
| `llm_enabled(review_depth)` is false | Local OCR via `rapidocr-onnxruntime` and Pillow |

`llm_enabled(review_depth)` requires `USE_LLM_REIVEWS` and the selected provider's
key: `OPENAI_API_KEY` for Basic and Standard, `ANTHROPIC_API_KEY` for Deep.

### After validation

`to_agent_request()` rebuilds the request with the prepared `diagram_text`, original `context` and `review_depth`, no image payload, and `use_llm_validator=False`. Agents therefore review extracted text only.

## Review routing

```mermaid
flowchart LR
    Client[Client]
    Design["POST /design"]
    Cost["POST /cost"]
    Security["POST /security"]
    Full["POST /full"]
    DA[DesignAgent]
    CA[CostAgent]
    SA[SecurityAgent]
    ORCH[ReviewOrchestrator]

    Client --> Design --> DA
    Client --> Cost --> CA
    Client --> Security --> SA
    Client --> Full --> ORCH
```

There are no dedicated `/availability` or `/resiliency` HTTP routes. Those specialists run only inside `/full`.

`review_depth` selects the LLM model on every review route. It changes agent
selection only on `/full`; single-concern routes always run their one agent.

## Full-review orchestration

`ReviewOrchestrator` compiles a LangGraph once at import time.

```mermaid
flowchart TD
    Start[START] --> Fan[Fan-out by review_depth]
    Fan --> D[design]
    Fan --> S[security]
    Fan --> C[cost]
    Fan --> A[availability]
    Fan --> R[resiliency]
    D --> Agg[aggregate]
    S --> Agg
    C --> Agg
    A --> Agg
    R --> Agg
    Agg --> End[END]
```

| `review_depth` | Agents run |
|---|---|
| `basic` | `design`, `security` |
| `standard` | `design`, `security`, `cost`, `availability`, `resiliency` |
| `deep` | Same five agents as `standard` today |

Deep uses Claude Opus by default without adding more specialists.

Selected agents run in parallel through LangGraph `Send`. Per-agent results merge with an annotated dict reducer. The aggregator then:

1. Concatenates findings and sorts them by severity: `CRITICAL`, `HIGH`, `MEDIUM`, `LOW`
2. Deduplicates recommendations while preserving first-seen order
3. Averages agent scores and rounds to an integer
4. Builds a mechanical summary from agent names and agent summaries

Aggregation does not call an LLM to rewrite the final summary.

## Specialist agent contract

Every specialist implements:

```text
agent.review(DesignReviewRequest) -> DesignReviewResponse
```

```mermaid
flowchart TD
    In[Prepared diagram_text + context + review_depth] --> Enabled{LLM enabled?}
    Enabled -->|Yes| Call[LangChain structured output]
    Call -->|Success| Score[score_from_findings]
    Call -->|Exception| Rules[Rule-based review]
    Enabled -->|No| Rules
    Rules --> Score
    Score --> Out[DesignReviewResponse]
```

When the LLM path is enabled, each agent builds:

```text
ChatPromptTemplate | chat_model.with_structured_output(...)
```

All agents in a request share its model from `get_chat_model(review_depth)`.
OpenAI uses `temperature=0`; Claude uses default sampling and native JSON
structured outputs. Vision extraction and optional semantic validation use the
same model tier. Specialization comes from prompts and output schemas.

| Agent | Concern | Rule-based fallback looks for |
|---|---|---|
| Design | Structure, coupling, scale, data flow | Single database; missing queue/Kafka |
| Security | Auth, encryption, network exposure | Missing auth keywords; missing TLS/encryption; database without private/VPC wording |
| Cost | Spend and capacity | Multiple databases; missing cache/CDN; missing autoscale/serverless |
| Availability | Failover and recovery | Missing load balancer; database without replica/failover; missing multi-region wording |
| Resiliency | Fault isolation | Missing retry/timeout/circuit breaker; fully synchronous flow; missing health checks |

LLM prompts instruct each agent to stay inside its concern, analyze only the provided diagram and context, and avoid inventing findings for areas that look fine.

## Scoring

`app/agents/scoring.py` computes an agent score as:

```text
max(100 - finding_count * 12, 0)
```

Severity does not change the numeric penalty. Severity is used when sorting aggregated findings.

## Supported inputs

### Review request: `DesignReviewRequest`

Used by `POST /api/v1/reviews/design`, `/cost`, `/security`, and `/full`.

| Field | Type | Required | Default | Notes |
|---|---|---|---|---|
| `diagram_text` | string or null | One of text or image | `null` | Mermaid, PlantUML, Graphviz DOT, or arrow-notation architecture diagram |
| `diagram_image_base64` | string or null | One of text or image | `null` | Raw base64 or a data URL |
| `diagram_image_media_type` | string | No | `image/png` | Used when the payload is not a data URL |
| `context` | string or null | No | `null` | Extra system context such as traffic or data sensitivity |
| `review_depth` | `basic` \| `standard` \| `deep` | No | `standard` | Selects the LLM model and, on `/full`, the specialists |
| `use_llm_validator` | boolean or null | No | `null` | `null` falls back to `USE_LLM_VALIDATOR` |

The UI can send:

- Pasted diagram text in Mermaid, PlantUML, Graphviz DOT, or arrow notation
- Optional free-text context
- An image file: PNG, JPEG, WebP, or GIF
- Review type: `full`, `design`, `security`, or `cost`
- Review depth: `basic`, `standard`, or `deep`
- Optional LLM diagram validator checkbox

Example architecture text that the current validator accepts:

```text
Client -> API Gateway -> Order Service -> PostgreSQL
```

### Other HTTP inputs

| Endpoint | Input |
|---|---|
| `GET /` | None. Returns the demo UI. |
| `GET /static/*` | Static frontend assets |
| `GET /api/` | None |
| `GET /health/` | None |
| `GET /api/v1/reviews/` | None |

### Runtime configuration

| Variable | Default | Role |
|---|---|---|
| `OPENAI_API_KEY` | unset | Required for Basic and Standard LLM calls |
| `ANTHROPIC_API_KEY` | unset | Required for Deep LLM calls |
| `OPENAI_MODEL_BASIC` | `gpt-4o-mini` | Model for Basic reviews |
| `OPENAI_MODEL_STANDARD` | `gpt-4o` | Model for Standard reviews; falls back to `OPENAI_MODEL` if set |
| `ANTHROPIC_MODEL_DEEP` | `claude-opus-5-6` | Model for Deep reviews |
| `USE_LLM_REIVEWS` | `false` | Master switch for LLM reviews, vision parsing, and the LLM validator |
| `USE_LLM_VALIDATOR` | `false` | Default for the optional semantic diagram validator |

Startup requires both keys to be nonblank, even if LLM reviews are disabled.
It checks presence without calling either provider.

Without the LLM path, agents use rule-based checks and image parsing uses local OCR.
Deep never falls back to OpenAI.

## Produced outputs

### Single-concern success: `DesignReviewResponse`

Returned by `/design`, `/cost`, and `/security`.

| Field | Type | Meaning |
|---|---|---|
| `agent` | string | `design-agent`, `cost-agent`, or `security-agent` |
| `score` | integer | `100 - 12 * findings`, floored at 0 |
| `summary` | string | LLM or rule-based summary |
| `findings` | `DesignFinding[]` | Issues found by that agent |
| `recommendations` | string[] | One recommendation per finding |

Single-concern responses do **not** include validation metadata or `image_parsed`.

### Full-review success: `ArchitectureReviewResponse`

Returned by `/full`.

| Field | Type | Meaning |
|---|---|---|
| `overall_score` | integer | Rounded average of agent scores |
| `summary` | string | Mechanical roll-up of agent summaries |
| `findings` | `DesignFinding[]` | Merged findings, sorted by severity |
| `recommendations` | string[] | Deduplicated recommendations |
| `agent_results` | object | Map of agent name to `DesignReviewResponse` |
| `agents_run` | string[] | Agents selected for the requested depth |
| `validation` | `DiagramValidationResult` or null | Pipeline validation result |
| `image_parsed` | boolean | Whether an image was parsed |

### Finding: `DesignFinding`

| Field | Type | Meaning |
|---|---|---|
| `severity` | `LOW` \| `MEDIUM` \| `HIGH` \| `CRITICAL` | Issue severity |
| `category` | string | Concern label such as `Security` or `Cost` |
| `issue` | string | What is missing or weak |
| `impact` | string | Why it matters |
| `recommendation` | string | Suggested improvement |

### Validation result: `DiagramValidationResult`

| Field | Type | Meaning |
|---|---|---|
| `is_valid` | boolean | Whether specialist review may proceed |
| `score` | integer 0–100 | Validation score |
| `reasons` | string[] | Human-readable check results |
| `validator` | `rule-based` \| `llm` \| `pipeline` | Public responses use `pipeline` |
| `diagram_text` | string or null | Text that was validated, including image extraction |
| `detected_format` | string or null | `mermaid`, `plantuml`, `graphviz`, `arrow`, or `image` |

### Error outputs

| Case | Status | Body shape |
|---|---|---|
| Missing both `diagram_text` and `diagram_image_base64` | 422 | FastAPI/Pydantic `detail` list |
| Invalid `review_depth` or other schema errors | 422 | FastAPI/Pydantic `detail` list |
| Pasted text is not a supported diagram format, or input fails architecture validation | 422 | `detail.message`, `detail.validation`, `detail.image_parsed` |
| Image base64 cannot be decoded, or OCR/vision extraction fails | 500 | Unhandled server error in the current code |

Example validation rejection:

```json
{
  "detail": {
    "message": "Input must be a supported architecture diagram in Mermaid, PlantUML, Graphviz DOT, or arrow notation.",
    "validation": {
      "is_valid": false,
      "score": 0,
      "reasons": [
        "Diagram text is not in a supported format.",
        "Supported diagram text formats: Mermaid flowchart/C4, PlantUML, Graphviz DOT, or arrow notation such as 'Client -> API Gateway -> Service'."
      ],
      "validator": "pipeline",
      "diagram_text": "def hello(): print(\"world\")",
      "detected_format": null
    },
    "image_parsed": false
  }
}
```

### Status endpoints

| Endpoint | Response |
|---|---|
| `GET /api/` | `{"status": "ok", "service": "arch-sentinel"}` |
| `GET /health/` | `{"status": "ok", "service": "arch-sentinel"}` |
| `GET /api/v1/reviews/` | `{"message": "Design review works"}` |

### UI output

The demo UI at `/` renders:

- Single-agent score, agent name, summary, and findings
- Full-review overall score, agents run, validation score, image-parsed chip, summary, and merged findings
- Validation failure reasons on HTTP 422

API text is inserted into the DOM only after `escapeHtml()`.

## Component map

```text
frontend/                     Demo UI
app/main.py                   FastAPI app, static UI, router wiring
app/config.py                 .env loading and LLM flags
app/api/routes/reivew_apis.py Review endpoints
app/services/review_prep.py   Validate-or-422 gate
app/services/image_parser.py  Vision LLM or OCR
app/services/llm.py           Shared model routing and structured calls
app/validators/pipeline.py    Image parse + rule validator + optional LLM validator
app/validators/rule_based.py  Deterministic architecture checks
app/validators/llm_validator.py Optional semantic diagram check
app/agents/orchestrator.py    LangGraph full review
app/agents/*_agent.py         Specialist reviewers
app/agents/scoring.py         Score and severity sort
app/prompts/                  ChatPromptTemplate definitions
app/models/                   Request, response, and LLM output schemas
```

## Current boundaries

- The API has no authentication and is intended as a local demo service.
- There is no persistence. Each review is independent.
- `/full` with `deep` currently runs the same agents as `standard`.
- Availability and resiliency reviews are available through `/full`, not as single-concern routes.
- Rule-based agents are keyword heuristics. They can miss issues that an LLM review would catch, and they can flag missing keywords even when the design is otherwise sound.
- Image decode and OCR failures currently surface as HTTP 500 rather than a structured 422.
