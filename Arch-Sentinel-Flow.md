# Arch Sentinel Flow

Arch Sentinel is a learning and demo service that reviews high-level system architecture. A client sends diagram text, a diagram image, checked image text, or a combination of those. The service validates that the input looks like architecture, then runs one specialist agent or a LangGraph full review and returns scored findings.

This document describes the **current** runtime workflow, supported inputs, and produced outputs.

## Purpose

The service helps a user inspect an architecture for design, security, cost, availability, and resiliency issues.

It is also a teaching app for agentic design:

- **LangChain** handles one agent's prompt, model call, and structured output.
- **LangGraph** handles full-review orchestration: fan-out, shared state, and aggregation.
- The pasted-text format gate always runs before specialist review. When AI is on, the LLM decides whether the input is an architecture. When AI is off, rule-based checks do that instead.
- Keyword review is used only when AI is off. When AI is on, a failed specialist is marked not assessed.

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
    Cache[In-memory answer cache]

    User --> UI
    User --> API
    UI --> API
    API --> Prep
    Prep -->|AI on| LLM
    Prep -->|AI off| OCR
    Prep --> Agents
    Prep --> Graph
    Agents --> LLM
    Graph --> Agents
    Agents --> API
    Graph --> API
    API --> Cache
    API --> User
```

FastAPI serves both the JSON API and the static UI. There is no database, authentication layer, or background worker. AI answers are kept in memory, up to 64, until the app restarts. A later request can reuse those answers unless it sets `fresh=true`.

## End-to-end workflow

Every review request follows the same gate: prepare the text, validate, then review. Specialist agents never run on unvalidated input.

```mermaid
flowchart TD
    Start[POST /api/v1/reviews/...] --> Schema{DesignReviewRequest valid?}
    Schema -->|No| E422a[HTTP 422 schema error]
    Schema -->|Yes| TextFmt{diagram_text present?}
    TextFmt -->|Yes| Format{Supported diagram format?}
    Format -->|No| E422b[HTTP 422 validation payload]
    Format -->|Yes| ImageText{image_text present?}
    TextFmt -->|No| ImageText
    ImageText -->|Yes| Combine[Use image_text instead of the image]
    ImageText -->|No| Image{diagram_image_base64 present?}
    Image -->|Yes| Parse[Extract text from image]
    Parse -->|Image unreadable| E422b
    Parse -->|AI on and call failed| E503[HTTP 503]
    Parse -->|Success| Combine
    Image -->|No| Combine
    Combine --> AI{AI on?}
    AI -->|Yes| Semantic[LLM diagram validator]
    AI -->|No| Rules[Rule-based diagram validator]
    Semantic -->|Call failed| E503
    Semantic -->|Not an architecture| E422b
    Rules -->|Fail| E422b
    Semantic -->|Pass| Route{Which endpoint?}
    Rules -->|Pass| Route
    Route -->|/design /cost /security| One[Single specialist agent]
    Route -->|/full| Full[LangGraph orchestrator]
    One --> Out1[DesignReviewResponse]
    Full --> Out2[ArchitectureReviewResponse]
```

The UI reads an image first with `POST /api/v1/reviews/read-image`, lets the user correct the text, and then posts that text as `image_text`. API clients can do the same or send the image on the review request.

### Step details

1. The UI or an API client posts JSON to a review endpoint.
2. Pydantic validates `DesignReviewRequest`. At least one of `diagram_text`, `diagram_image_base64`, or `image_text` is required.
3. If `diagram_text` is present, it must be Mermaid flowchart/C4, PlantUML, Graphviz DOT, or arrow notation. Unsupported text is rejected before image parsing.
4. If `image_text` is present, it is used instead of the image. Otherwise, if an image is present, `app/services/image_parser.py` extracts text. A present image must be readable even when pasted text is also sent. When both pasted text and image text are used, the image text is appended under a `[From image]` marker. Image-only input skips the text format gate.
5. When AI is on, `LLMDiagramValidator` alone decides whether the input is an architecture. If the call fails, the API returns HTTP `503`.
6. When AI is off, `RuleBasedDiagramValidator` decides instead.
7. Invalid diagrams return HTTP `422`. Specialist agents are not called.
8. `/design`, `/cost`, and `/security` call one agent. `/full` goes through `ReviewOrchestrator`.
9. The API returns JSON. The UI renders the score, overview, findings, and recommendations after escaping API text.

## Input preparation and validation

```mermaid
flowchart TD
    Req[DesignReviewRequest] --> Strip[Strip diagram_text]
    Strip --> HasText{Pasted text present?}
    HasText -->|Yes| Fmt[Detect Mermaid / PlantUML / Graphviz / arrow]
    Fmt -->|Unsupported| Reject
    Fmt -->|Supported| HasChecked{image_text present?}
    HasText -->|No| HasChecked
    HasChecked -->|Yes| Text[Use image_text]
    HasChecked -->|No| HasImg{Image present?}
    HasImg -->|Yes| Decode[Decode base64 or data URL]
    Decode --> Vision{AI on?}
    Vision -->|Yes| VLLM[Vision LLM extraction]
    VLLM -->|Success| Text
    VLLM -->|Call failed| Err
    Vision -->|No| OCR[RapidOCR + Pillow]
    OCR --> Text
    HasImg -->|No| Text
    Text --> On{AI on?}
    On -->|Yes| LV[LLMDiagramValidator]
    On -->|No| RB[RuleBasedDiagramValidator]
    LV -->|Call failed| Err[ai_error, HTTP 503]
    LV -->|Valid| Accept[PreparedReviewInput]
    LV -->|Invalid| Reject[is_valid = false]
    RB -->|score >= 55, recognizable parts, not code, not unsupported diagram| Accept
    RB -->|Otherwise| Reject
```

### Diagram format gate

When `diagram_text` is provided, `app/validators/formats.py` accepts only:

| Format | How it is recognized |
|---|---|
| Mermaid | `flowchart`, `graph`, `C4Context`/`C4Container`/`C4Component`/`C4Dynamic`/`C4Deployment`, or `architecture-beta`, with at least one relationship |
| PlantUML | `@startuml` ... `@enduml` with component relationships; class diagrams are rejected |
| Graphviz DOT | `digraph`/`graph` with a `{ ... }` body and edges |
| Arrow notation | Lines such as `Client -> API Gateway -> Order Service` |

Markdown fences such as ```` ```mermaid ```` are unwrapped. Sequence, class, pie, and other non-architecture Mermaid types are rejected. Image-only OCR/vision text and checked `image_text` skip this gate and still go through the architecture checks.

### Rule-based validator

`RuleBasedDiagramValidator` starts at score 100 and subtracts points for:

| Check | Effect |
|---|---|
| Text shorter than 20 characters | −40 |
| Connected boxes not recognizable as parts of a software system | −30 |
| No relationship markers such as `->`, `calls`, `connects` | −20 |
| Source-code patterns such as `def`, `class`, `import`, or code that uses arrows | −35 |
| Low-level UML wording such as `class diagram` or `uml sequence` | −25 |

System parts are taken from boxes that a connection touches. Image-extracted text can also use each line as a box, because OCR often misses arrows. Image text is checked on its own for code and for sequence, class, state, and ER diagrams, even when valid pasted text is also present.

The diagram passes only when the score is at least **55**, the boxes are recognizable as a software system (two parts including a technical one, or a chain of named services), the text is not code, and it is not an unsupported sequence, class, state, or ER diagram.

### Image parsing

Images arrive as base64 JSON. A `data:image/...;base64,` prefix is accepted. The parser detects PNG, JPEG, WebP, or GIF from the decoded bytes. SVG and BMP are rejected by the API. The web page converts SVG to PNG before upload.

| Condition | Parser |
|---|---|
| AI on | Vision LLM. If the call fails, HTTP `503`; OCR is not used |
| AI off | Local OCR via `rapidocr-onnxruntime` and Pillow |

AI is on when `USE_LLM_REVIEWS` is true. The chosen provider also needs a key.

`POST /api/v1/reviews/read-image` uses the same parser and returns the extracted text so the user can correct it. If the model reports that no architecture diagram was found, the API returns HTTP `422`.

### After validation

`to_agent_request()` rebuilds the request with the prepared `diagram_text`, stripped `context`, `review_depth`, and `provider`, and with no image or `image_text` payload. Agents therefore review extracted text only.

## Review routing

```mermaid
flowchart LR
    Client[Client]
    Options["GET /options"]
    Read["POST /read-image"]
    Design["POST /design"]
    Cost["POST /cost"]
    Security["POST /security"]
    Full["POST /full"]
    DA[DesignAgent]
    CA[CostAgent]
    SA[SecurityAgent]
    ORCH[ReviewOrchestrator]

    Client --> Options
    Client --> Read
    Client --> Design --> DA
    Client --> Cost --> CA
    Client --> Security --> SA
    Client --> Full --> ORCH
```

There are no dedicated `/availability` or `/resiliency` HTTP routes. Those specialists run only inside `/full`.

`GET /api/v1/reviews/options` lists providers that have a key, and their models. It never returns keys. `POST /api/v1/reviews/read-image` reads an image without reviewing it.

`provider` and `review_depth` select the LLM model on every review route and on `/read-image`. `review_depth` changes agent selection only on `/full`; single-concern routes always run their one agent.

## Full-review orchestration

`ReviewOrchestrator` compiles a LangGraph once at import time.

```mermaid
flowchart TD
    Start[START] --> Fan{review_depth}
    Fan -->|basic| D[design]
    Fan -->|basic| S[security]
    Fan -->|standard or deep| D
    Fan -->|standard or deep| S
    Fan -->|standard or deep| C[cost]
    Fan -->|standard or deep| A[availability]
    Fan -->|standard or deep| R[resiliency]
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

Deep uses a stronger model without adding more specialists.

Selected agents run in parallel through LangGraph `Send`. Per-agent results merge with an annotated dict reducer. The aggregator then:

1. Concatenates findings and sorts them by severity: `CRITICAL`, `HIGH`, `MEDIUM`, `LOW`
2. Deduplicates recommendations while preserving first-seen order
3. Averages the agent scores that are not `None`, rounds to one decimal place, then applies the High/Critical score limits. If every score is `None`, `overall_score` is `None`
4. Builds a mechanical summary from agent names and agent summaries

Aggregation does not call an LLM to rewrite the final summary.

## Specialist agent contract

Every specialist implements:

```text
agent.review(DesignReviewRequest) -> DesignReviewResponse
```

```mermaid
flowchart TD
    In[Prepared diagram_text + context + review_depth + provider] --> Enabled{LLM enabled?}
    Enabled -->|Yes| Call[LangChain structured output]
    Call -->|Success| Score[score_from_findings]
    Call -->|Exception| None[Not assessed, no score]
    None --> Out
    Enabled -->|No| Cost{Cost specialist?}
    Cost -->|Yes| None
    Cost -->|No| Rules[Rule-based review]
    Rules -->|Finding| Score
    Rules -->|No finding| None
    Score --> Out[DesignReviewResponse]
```

When the LLM path is enabled, each agent builds:

```text
ChatPromptTemplate | chat_model.with_structured_output(...)
```

All agents in a request share its model from `get_chat_model(provider, review_depth)`.
Each depth has a fixed effort level; Claude uses native JSON
structured outputs. Vision extraction and the architecture check use the
same model tier. Specialization comes from prompts and output schemas.

| Agent | Concern | With AI off, rules look for |
|---|---|---|
| Design | Structure, coupling, scale, data flow | Input says the database is a single instance, or people wait for work to finish with no queue or events |
| Security | Auth, encryption, network exposure | Input says there is no authentication, no encryption, or a public database |
| Cost | Spend and capacity | No useful keyword rules. Cost is not assessed |
| Availability | Failover and recovery | Input says there is no load balancer, a single database instance, or a single region or site |
| Resiliency | Fault isolation | Input says there are no timeouts, retries, or health checks, or that people wait for work to finish |

Rules report a problem only when the input states it. A missing word is not assessed. A topic that appears without a plain problem is marked mentioned. Rules give no score unless they find a problem.

LLM prompts instruct each agent to stay inside its concern, analyze only the provided diagram and context, and avoid inventing findings for areas that look fine.

## Scoring

`app/agents/scoring.py` computes an agent score as:

```text
max(100 - sum(points for each finding), 0)
```

A Critical finding takes off 10 points, High 7.5, Medium 5, and Low 2.5. Severity is also used when sorting aggregated findings.

Any Critical finding limits the score to 50, and any High finding limits it to 75. The same limits apply to the overall score. The overall score leaves out specialists whose score is `None`.

## Supported inputs

### Review request: `DesignReviewRequest`

Used by `POST /api/v1/reviews/design`, `/cost`, `/security`, and `/full`.

| Field | Type | Required | Default | Notes |
|---|---|---|---|---|
| `diagram_text` | string or null | One of text, image, or `image_text` | `null` | Mermaid, PlantUML, Graphviz DOT, or arrow-notation architecture diagram |
| `diagram_image_base64` | string or null | One of text, image, or `image_text` | `null` | Raw base64 or a data URL. Ignored when `image_text` is also sent |
| `image_text` | string or null | One of text, image, or `image_text` | `null` | Text from `/read-image` after the user checked it; used instead of the image |
| `diagram_image_media_type` | string | No | `image/png` | Accepted on the request. The parser detects the real type from the image bytes |
| `context` | string or null | No | `null` | Extra system context such as traffic or data sensitivity |
| `review_depth` | `basic` \| `standard` \| `deep` | No | `standard` | Selects the LLM model and, on `/full`, the specialists |
| `provider` | `openai` \| `anthropic` | No | A provider that has a key, or `openai` | Selects OpenAI or Claude. A provider without a key returns HTTP `503` |
| `fresh` | boolean | No | `false` | Ask the AI again instead of reusing earlier answers |

### Image read: `ImageReadRequest`

Used by `POST /api/v1/reviews/read-image`.

| Field | Type | Required | Default | Notes |
|---|---|---|---|---|
| `diagram_image_base64` | string | Yes | | Raw base64 or a data URL |
| `review_depth` | `basic` \| `standard` \| `deep` | No | `standard` | Selects the vision model when AI is on |
| `provider` | `openai` \| `anthropic` | No | A provider that has a key, or `openai` | Selects the vision provider |
| `fresh` | boolean | No | `false` | Ask the AI again instead of reusing an earlier reading |

The UI can send:

- Pasted diagram text in Mermaid, PlantUML, Graphviz DOT, or arrow notation
- Optional free-text context
- An image file: PNG, JPEG, WebP, GIF, or SVG. The browser converts SVG to PNG
- After `/read-image`, the corrected text as `image_text`
- Review type: `full`, `design`, `security`, or `cost`
- Review depth: `basic`, `standard`, or `deep`
- Provider, when AI is on and at least one key is set
- Fresh review, when AI is on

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
| `GET /api/v1/reviews/options` | None |
| `POST /api/v1/reviews/read-image` | `ImageReadRequest` |

### Runtime configuration

| Variable | Default | Role |
|---|---|---|
| `OPENAI_API_KEY` | unset | Enables OpenAI. AI review needs at least one key |
| `ANTHROPIC_API_KEY` | unset | Enables Claude. AI review needs at least one key |
| `OPENAI_MODEL_BASIC` | `gpt-6-luna` | OpenAI model for Basic |
| `OPENAI_MODEL_STANDARD` | `gpt-6.1-terra` | OpenAI model for Standard |
| `OPENAI_MODEL_DEEP` | `gpt-6.2-sol` | OpenAI model for Deep |
| `ANTHROPIC_MODEL_BASIC` | `claude-haiku-5-5` | Claude model for Basic |
| `ANTHROPIC_MODEL_STANDARD` | `claude-sonnet-5-6` | Claude model for Standard |
| `ANTHROPIC_MODEL_DEEP` | `claude-opus-5-6` | Claude model for Deep |
| `USE_LLM_REVIEWS` | `false` | Master switch for LLM reviews, vision parsing, and the LLM validator |

With AI on, startup requires at least one key.
It checks presence without calling either provider.

Without the LLM path, agents use rule-based checks and image parsing uses local OCR.
The app never switches provider by itself.

## Produced outputs

### Single-concern success: `DesignReviewResponse`

Returned by `/design`, `/cost`, and `/security`.

| Field | Type | Meaning |
|---|---|---|
| `agent` | string | `design-agent`, `cost-agent`, or `security-agent` |
| `score` | number or null | 100 minus the points for each finding, floored at 0 and limited by the worst finding. `null` when the specialist could not assess the design, including cost with AI off and a rule review that found no stated problem |
| `summary` | string | LLM or rule-based summary |
| `overview` | `ReviewOverview` or null | What was understood, how the review ran, the checks, and the conclusion |
| `findings` | `DesignFinding[]` | Issues found by that agent |
| `recommendations` | string[] | One recommendation per finding |

Single-concern responses do **not** include validation metadata or `image_parsed`.

### Full-review success: `ArchitectureReviewResponse`

Returned by `/full`.

| Field | Type | Meaning |
|---|---|---|
| `overall_score` | number or null | Average of agent scores that are not `None`, to one decimal place, then limited by the worst finding. `null` when no specialist gave a score |
| `summary` | string | Mechanical roll-up of agent summaries |
| `overview` | `ReviewOverview` or null | Combined explanation of the full review |
| `findings` | `DesignFinding[]` | Merged findings, sorted by severity |
| `recommendations` | string[] | Deduplicated recommendations |
| `agent_results` | object | Map of agent name to `DesignReviewResponse` |
| `agents_run` | string[] | Agents selected for the requested depth |
| `validation` | `DiagramValidationResult` or null | Pipeline validation result |
| `image_parsed` | boolean | Whether image text was used, from a parsed image or from `image_text` |

### Overview: `ReviewOverview`

| Field | Type | Meaning |
|---|---|---|
| `review_method` | `llm` \| `rules` \| `none` | How the review was done. `none` means nothing was assessed |
| `not_assessed` | string[] | Full-review specialists that could not assess the design |
| `model` | string or null | Model that wrote the findings, or `null` when only rules ran |
| `ai_answers` | integer | AI answers used by this request |
| `reused_answers` | integer | How many of those answers came from an earlier request |
| `reused_from` | datetime or null | When the oldest reused answer was given |
| `understanding` | string | What the review understood from the input |
| `approach` | string[] | How the review was done, step by step |
| `checks` | `SpecialistCheck[]` | What each specialist looked for |
| `conclusion` | string | What the checks led to |
| `standards` | object[] | Title and source links for every standard the findings cite |

Each check has `specialist`, `area`, `looked_for`, and `result`: `issue_found`, `no_issue`, `not_assessed`, or, with AI off, `mentioned`.

### Image read success: `ImageReadResponse`

| Field | Type | Meaning |
|---|---|---|
| `image_text` | string | Text extracted from the image |
| `model` | string or null | Vision model that read the image, or `null` when local OCR ran |
| `reused_from` | datetime or null | When this image was first read, if the answer is reused |

### Options success: `ReviewOptions`

| Field | Type | Meaning |
|---|---|---|
| `ai_on` | boolean | Whether `USE_LLM_REVIEWS` is on |
| `providers` | object[] | Providers that have a key, with `id`, `name`, and models by depth. Empty when AI is off |

### Finding: `DesignFinding`

| Field | Type | Meaning |
|---|---|---|
| `severity` | `LOW` \| `MEDIUM` \| `HIGH` \| `CRITICAL` | Issue severity |
| `category` | string | Concern label such as `Security` or `Cost` |
| `issue` | string | What is missing or weak |
| `impact` | string | Why it matters |
| `recommendation` | string | Suggested improvement |
| `standards` | string[] | IDs from `app/standards/*.json` |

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
| Missing `diagram_text`, `diagram_image_base64`, and `image_text` | 422 | FastAPI/Pydantic `detail` list |
| Invalid `review_depth`, `provider`, or other schema errors | 422 | FastAPI/Pydantic `detail` list |
| Pasted text is not a supported diagram format, or input fails architecture validation | 422 | `detail.message`, `detail.validation`, `detail.image_parsed` |
| AI is on but the image-reading or architecture check call fails, or the chosen provider has no key | 503 | `detail` message |
| Image cannot be decoded or is an unsupported type, OCR finds no text, or `/read-image` finds no architecture diagram | 422 | `detail.message`, `detail.validation`, `detail.image_parsed` |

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

- The review score, or “Not assessed” when there is no score
- A finding count, severity tally, and a note when a High or Critical finding limited the score
- Which model ran, or that keyword rules ran
- A reuse note when earlier AI answers were used
- The overview: what was understood, how the review ran, what it looked for, and the conclusion
- Findings, cited standards, and a CSV download
- Validation failure reasons and the validation score on HTTP 422

The page does not show `agent`, the raw `summary`, `agents_run`, or an `image_parsed` chip. API text is inserted into the DOM only after `escapeHtml()`.

## Component map

```text
frontend/                       Demo UI
app/main.py                     FastAPI app, static UI, router wiring
app/config.py                   .env loading and LLM flags
app/api/routes/review_apis.py   Review, options, and read-image endpoints
app/services/review_prep.py     Validate-or-422 gate
app/services/image_parser.py    Vision LLM or OCR
app/services/llm.py             Shared model routing and structured calls
app/services/answer_cache.py    In-memory reuse of AI answers
app/services/diagram_facts.py   Component and connection listing without an LLM
app/services/standards.py       Loads standards and checks cited IDs
app/validators/pipeline.py      Image parse + LLM validator, or rule validator when AI is off
app/validators/formats.py       Pasted-text format gate
app/validators/rule_based.py    Deterministic architecture checks
app/validators/vocabulary.py    Words that mark a box as part of a system
app/validators/llm_validator.py Architecture check when AI is on
app/agents/orchestrator.py      LangGraph full review
app/agents/*_agent.py           Specialist reviewers
app/agents/keyword_rules.py     Shared rule engine for when AI is off
app/agents/overview.py          Review explanation
app/agents/scoring.py           Score and severity sort
app/prompts/                    ChatPromptTemplate definitions
app/standards/                  Architecture standards per specialist
app/models/                     Request, response, and LLM output schemas
```

## Current boundaries

- The API has no authentication and is intended as a local demo service.
- There is no database. AI answers stay in memory until restart and can be reused across requests.
- `/full` with `deep` currently runs the same agents as `standard`.
- Availability and resiliency reviews are available through `/full`, not as single-concern routes.
- Rule-based agents are keyword heuristics. They report only problems the input states, so they miss issues that an LLM review would catch. Areas the input does not mention are marked not assessed. Cost has no useful rules, so it is not assessed when AI is off.
