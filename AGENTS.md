# Arch Sentinel

Arch Sentinel is a learning/demo multi-agent architecture review app. It accepts architecture diagram text and/or a diagram image, validates that the input is high-level architecture, then runs specialist review agents and returns scored findings.

Treat LLM findings as a first-pass review aid for learning and demos. Human review remains required for security-critical systems.

- **Language:** Python 3.14+ (`.python-version` is `3.14`)
- **Package manager:** `uv` (always prefix Python commands with `uv run`)
- **App entry:** `app.main:app`

## Objective

Help a user review a system architecture for design, security, cost, availability, and resiliency issues.

The project is also meant to teach agentic design:

- LangChain handles one agent's LLM call and structured output.
- LangGraph handles multi-agent orchestration, parallel fan-out, shared state, and aggregation.
- Rule based deterministic checks run before expensive LLM calls.
- Each specialist can fall back to rule-based review when the LLM path is unavailable.

## Technology Stack

- **API / UI host:** FastAPI + Uvicorn
- **Validation / schemas:** Pydantic v2
- **Orchestration:** LangGraph (`StateGraph`, `Send` fan-out, annotated reducers)
- **LLM calls:** LangChain structured output via `langchain-openai` (Basic/Standard) and `langchain-anthropic` (Deep)
- **Image parsing:** vision LLM when the LLM path is enabled; otherwise local OCR via `rapidocr-onnxruntime` + Pillow
- **Config:** `python-dotenv` loaded from `.env` in `app/config.py`
- **Frontend:** static HTML/CSS/JS in `frontend/`, served by FastAPI at `/` and `/static`

There is currently no database, auth layer, pytest/ruff/mypy setup, or CI config.

## Architecture

```text
UI (/) or API client
  -> FastAPI routes
  -> review_prep.prepare_or_reject()
       1. restrict pasted diagram_text to a supported format
       2. parse image if diagram_image_base64 is present
       3. always run rule-based diagram validator
       4. optionally run LLM diagram validator
       5. reject invalid input with HTTP 422
  -> specialist agent(s) or LangGraph orchestrator
  -> JSON review response
```

### Request flow

1. `POST /api/v1/reviews/{design|cost|security|full}` accepts `DesignReviewRequest`.
2. Input must include `diagram_text` and/or `diagram_image_base64`.
3. Pasted `diagram_text` must be Mermaid flowchart/C4, PlantUML, Graphviz DOT, or arrow notation. Image-only uploads skip this format gate.
4. If an image is present, `app/services/image_parser.py` extracts text. Pasted text and image text are combined when both are sent.
5. `DiagramValidationPipeline` always runs `RuleBasedDiagramValidator`. The optional LLM validator runs only when rules pass and `use_llm_validator` or `USE_LLM_VALIDATOR` is true.
6. Invalid diagrams return HTTP `422` and specialist agents are not called.
7. Single-concern routes call one agent. `/full` goes through `ReviewOrchestrator`.

### Full-review orchestration

`app/agents/orchestrator.py` compiles a LangGraph:

- `review_depth=basic` runs `design` + `security`
- `review_depth=standard` and `deep` currently run all five specialists
- `review_depth` selects the LLM tier on every review route, including single-concern routes
- Agents run in parallel via `Send`
- The aggregator merges findings, sorts by severity, dedupes recommendations, and averages agent scores
- Aggregation is mechanical. Do not add a second free-form LLM rewrite of the final summary.

### Shared agent contract

Every specialist implements:

```text
agent.review(DesignReviewRequest) -> DesignReviewResponse
```

Each agent:

1. Builds `prompt | chat_model.with_structured_output(...)` when `llm_enabled(review_depth)` is true
2. Tries the LLM path
3. Falls back to keyword/heuristic review if the LLM is unavailable or throws

All findings use `DesignFinding` with severity `LOW | MEDIUM | HIGH | CRITICAL`.

Scoring lives in `app/agents/scoring.py`: start at 100, subtract 12 per finding, floor at 0.

## Project Structure

```text
app/
  main.py                 FastAPI app, static UI, router wiring
  config.py               .env loading and LLM flags
  api/routes/
    home.py               GET /api/
    health_check.py       GET /health/
    reivew_apis.py        review endpoints (filename spelling is existing)
  agents/
    orchestrator.py       LangGraph full review
    design_agent.py
    security_agent.py
    cost_agent.py
    availability_agent.py 
    resiliency_agent.py
    scoring.py
  prompts/                ChatPromptTemplate definitions
  models/                 request/response and LLM output schemas
  services/
    llm.py                shared model routing and structured calls
    image_parser.py       vision LLM or OCR
    review_prep.py        validate-or-422 gate
  validators/
    pipeline.py
    formats.py
    rule_based.py
    llm_validator.py
frontend/                 demo UI
tests/                    unittest tests for diagram formats, model routing, and evals
evals/                    labelled datasets and scoring for the gate and specialists
examples/                 empty placeholder
docs/                     empty placeholder
```

Keep this layout. Put new agents in `app/agents/`, prompts in `app/prompts/`, schemas in `app/models/`, and validation in `app/validators/`.

## Commands

- **Install dependencies:** `uv sync`
- **Run app locally:** `uv run uvicorn app.main:app --reload`
- **UI:** `http://localhost:8000`
- **OpenAPI docs:** `http://localhost:8000/docs`
- **Run evals (offline, rules only):** `uv run python -m evals`
- **Import check:** `uv run python -c "from app.main import app"`

Useful endpoints:

- `GET /api/`
- `GET /health/`
- `GET /api/v1/reviews/`
- `POST /api/v1/reviews/design`
- `POST /api/v1/reviews/cost`
- `POST /api/v1/reviews/security`
- `POST /api/v1/reviews/full`

`pytest`, `ruff`, and `mypy` are not project dependencies yet. Ask before adding them.

## Configuration

Copy `.env.example` to `.env` for local use. Never commit `.env`.
Startup requires both provider keys to be nonblank, even in rule-only mode.
It checks presence without calling the providers.

| Variable | Default | Role |
|---|---|---|
| `OPENAI_API_KEY` | unset | Required for Basic and Standard LLM calls |
| `ANTHROPIC_API_KEY` | unset | Required for Deep LLM calls |
| `OPENAI_MODEL_BASIC` | `gpt-4o-mini` | Model for Basic reviews |
| `OPENAI_MODEL_STANDARD` | `gpt-4o` | Model for Standard reviews; falls back to `OPENAI_MODEL` if set |
| `ANTHROPIC_MODEL_DEEP` | `claude-opus-5-6` | Model for Deep reviews |
| `USE_LLM_REIVEWS` | `false` | Master switch for LLM reviews, vision parsing, and the LLM validator. Existing spelling is `REIVEWS`. |
| `USE_LLM_VALIDATOR` | `false` | Default for the optional semantic diagram validator |

`llm_enabled(review_depth)` is true only when `USE_LLM_REIVEWS` is truthy **and** the key for that depth is set. An API key alone does not enable LLM reviews.

Without the LLM path, agents use rule-based checks and image parsing uses local OCR. Deep does not fall back to OpenAI.

## Code Conventions

- Use type hints on function parameters and return values.
- Prefer modern built-in generics (`list[str]`, `dict[str, Any]`) and `str | None` in new code. Some existing models still use `Optional` / `List`.
- Validate external input and LLM output with Pydantic v2 models.
- Keep prompts in `app/prompts/` and LLM output schemas in `app/models/`.
- Keep specialist prompts grounded: analyze only the provided diagram/context, do not invent findings for areas that look fine, and stay inside that agent's concern.
- Use LangChain `with_structured_output(...)` for LLM responses.
- Keep `temperature=0` for OpenAI. Leave Claude sampling parameters unset because current Opus models reject non-default values.
- Select the model with `get_chat_model(review_depth)`. Specialists share the selected model within a request and differ by prompt and schema.
- Log whether the LLM path or rule-based path ran. Use module loggers; do not log secrets, raw API keys, or full image payloads.
- Preserve the validate-then-review order. Specialist agents must not run on unvalidated input.
- Preserve graceful fallback: LLM failure should degrade to rules, not crash the whole review.
- Frontend output must keep using `escapeHtml()` before inserting API text into the DOM.
- Match existing public request/response fields unless the task is an intentional API change.

## Security

- **Never** read, print, log, or commit `.env` files or hardcoded secrets.
- Load credentials only through `app/config.py` / environment variables.
- The API currently has no authentication. Treat this as a local demo service.
- Reject non-architecture input before calling specialist LLMs.
- Do not send diagram images or review text to an LLM unless the LLM path is enabled.
- Keep hallucination controls intact: validation gate, structured schemas, grounded prompts, rule fallback, and mechanical aggregation.
- Do not weaken the rule-based validator just to make a sample request pass.
- Image uploads arrive as base64 JSON. Validate decode failures and keep OCR/LLM extraction from inventing architecture that is not in the image.
- Ask before adding new third-party dependencies to `pyproject.toml`.

## Testing

Run the automated suite with `USE_LLM_REIVEWS=false uv run python -m unittest discover -s tests`.

When changing behavior:

1. Add focused tests under `tests/` for the changed unit or API path.
2. Prefer tests that do not require provider credentials: validators, scoring, request validation, rule-based agents, orchestrator depth selection, and 422 rejection of non-architecture input.
3. Mock LLM calls. Do not make live provider requests in tests.
4. Cover both success and rejection paths for review endpoints.
5. To smoke-test the running app, use:
   - `uv run python -c "from app.main import app"`
   - `uv run uvicorn app.main:app --reload`
   - curl or `/docs` against the affected endpoint
   - the UI at `/` if the change affects request/response rendering

Run `uv run python -m evals` before and after changing validators, rules, or prompts. Do not edit labels just to raise a score. `--live`, `--judge`, and `--judge-report` make paid provider calls, so ask before using them.

Ask before adding `pytest` or other test tools to `pyproject.toml`.

## Definition of Done

A task is complete only when:

1. The change matches the architecture above: validate first, keep specialist boundaries, preserve fallbacks.
2. New or modified behavior has corresponding tests in `tests/` when a test runner is available; otherwise the affected API/UI path has been exercised manually.
3. The app still imports and the changed review path works with rule-based mode (`USE_LLM_REIVEWS` unset/false).
4. No secrets were added to source, logs, or committed files.
