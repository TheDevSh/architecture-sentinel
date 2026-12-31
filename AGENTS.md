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
- Rule-based review is used only when AI is off. When AI is on, a failed call is reported, never replaced by rules.

## Technology Stack

- **API / UI host:** FastAPI + Uvicorn
- **Validation / schemas:** Pydantic v2
- **Orchestration:** LangGraph (`StateGraph`, `Send` fan-out, annotated reducers)
- **LLM calls:** LangChain structured output via `langchain-openai` and `langchain-anthropic`
- **Image parsing:** vision LLM when AI is on, with no fallback; local OCR only when it is off via `rapidocr-onnxruntime` + Pillow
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
       3. AI on: LLM diagram validator decides. AI off: rule-based validator decides
       4. reject invalid input with HTTP 422
  -> specialist agent(s) or LangGraph orchestrator
  -> JSON review response
```

### Request flow

1. `POST /api/v1/reviews/{design|cost|security|full}` accepts `DesignReviewRequest`.
2. Input must include `diagram_text`, `diagram_image_base64`, and/or `image_text`. The UI reads an image with `/read-image`, lets the user correct the text, and sends it as `image_text`, which replaces the image.
3. Pasted `diagram_text` must be Mermaid flowchart/C4, PlantUML, Graphviz DOT, or arrow notation. Image-only uploads skip this format gate.
4. If an image is present, `app/services/image_parser.py` extracts text. Pasted text and image text are combined when both are sent.
5. `DiagramValidationPipeline` uses only `LLMDiagramValidator` when AI is on, and only `RuleBasedDiagramValidator` when it is off. If the AI call fails, the request returns HTTP `503`. The format check in step 3 always runs, because it is about what can be read, not whether the design is an architecture.
6. Invalid diagrams return HTTP `422` and specialist agents are not called.
7. Single-concern routes call one agent. `/full` goes through `ReviewOrchestrator`.

### Full-review orchestration

`app/agents/orchestrator.py` compiles a LangGraph:

- `review_depth=basic` runs `design` + `security`
- `review_depth=standard` and `deep` currently run all five specialists
- `provider` and `review_depth` select the model on every review route, including single-concern routes
- Agents run in parallel via `Send`
- The aggregator merges findings, sorts by severity, dedupes recommendations, and averages agent scores
- Aggregation is mechanical. Do not add a second free-form LLM rewrite of the final summary.

### Shared agent contract

Every specialist implements:

```text
agent.review(DesignReviewRequest) -> DesignReviewResponse
```

Each agent:

1. Builds `prompt | chat_model.with_structured_output(...)` when AI is on
2. Tries the LLM path
3. When AI is off, uses keyword rules. When AI is on and the call fails, returns "not assessed" with `score=None`. Keyword rules live in `app/agents/keyword_rules.py`. They report a problem only when the input states it. A missing word is "not assessed", never a finding. A topic that appears without a plain problem is "mentioned", never "no issue", and rules give no score unless they find a problem. The cost agent has no useful rules, so it returns `score=None` and "not assessed" instead

Every response carries a `ReviewOverview` built in `app/agents/overview.py`: the model that ran, what was understood, the approach, the checks, and the conclusion. The LLM supplies the understanding, checks, and per-agent conclusion. Everything else is built mechanically.

All findings use `DesignFinding` with severity `LOW | MEDIUM | HIGH | CRITICAL`.

Scoring lives in `app/agents/scoring.py`: start at 100, subtract points for each finding by severity (Critical 10, High 7.5, Medium 5, Low 2.5), floor at 0. Any Critical finding limits a score to 50 and any High to 75, for each specialist and for the overall score. The overall score leaves out specialists whose score is `None`.

## Project Structure

```text
app/
  main.py                 FastAPI app, static UI, router wiring
  config.py               .env loading and LLM flags
  api/routes/
    home.py               GET /api/
    health_check.py       GET /health/
    review_apis.py        review endpoints
  agents/
    orchestrator.py       LangGraph full review
    design_agent.py
    security_agent.py
    cost_agent.py
    availability_agent.py 
    resiliency_agent.py
    scoring.py
    overview.py           explains each review
    keyword_rules.py      shared rule engine for when AI is off
  prompts/                ChatPromptTemplate definitions
  standards/              architecture standards per specialist (JSON)
  models/                 request/response and LLM output schemas
  services/
    answer_cache.py       reuses AI answers and records when it does
    llm.py                shared model routing and structured calls
    image_parser.py       vision LLM or OCR
    standards.py          loads standards, checks cited IDs
    diagram_facts.py      lists components without an LLM
    review_prep.py        validate-or-422 gate
  validators/
    pipeline.py
    formats.py
    rule_based.py
    vocabulary.py         words that mark a box as part of a system
    llm_validator.py
frontend/                 demo UI
tests/                    unittest tests for diagram formats, model routing, and evals
evals/                    labelled datasets and scoring for the gate and specialists
examples/                 empty placeholder
docs/                     cloud architecture guidelines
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
- `GET /api/v1/reviews/options`
- `POST /api/v1/reviews/read-image`
- `POST /api/v1/reviews/full`

`pytest`, `ruff`, and `mypy` are not project dependencies yet. Ask before adding them.

## Configuration

Copy `.env.example` to `.env` for local use. Never commit `.env`.
With AI on, startup requires at least one provider key. It checks presence without calling the providers.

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
| `USE_LLM_REVIEWS` | `false` | Master switch: AI validates and reviews when on, static rules when off. Also turns on vision parsing. |

AI is on when `USE_LLM_REVIEWS` is truthy. A key alone does not turn it on. The UI lists only providers with a key, and a request for a provider without one returns HTTP 503.

With AI off, agents use rule-based checks and image parsing uses local OCR. The app never switches provider by itself.

## Code Conventions

- Use type hints on function parameters and return values.
- Prefer modern built-in generics (`list[str]`, `dict[str, Any]`) and `str | None` in new code. Some existing models still use `Optional` / `List`.
- Validate external input and LLM output with Pydantic v2 models.
- Keep prompts in `app/prompts/` and LLM output schemas in `app/models/`.
- Review checks live in `app/standards/{category}.json`, not in prompt text. Keep each check to a sentence or two. Give it a source only if the linked page really covers it, and leave `sources` empty for this project's own checks. Never reuse or renumber an ID.
- Build specialist prompts with `build_review_prompt` in `app/prompts/shared.py`, which adds the shared evidence, severity, input-safety, and output rules. A problem that more than one specialist can report gets its level in `FIXED_LEVELS`, with the specialists that own it, never in one specialist's prompt. Do not use names from `evals/datasets/` as prompt examples.
- Keep specialist prompts grounded: analyze only the provided diagram/context, do not invent findings for areas that look fine, and stay inside that agent's concern.
- Use LangChain `with_structured_output(...)` for LLM responses.
- Reused AI answers must be visible: wrap review routes in `track_answers(request.fresh)` and report reuse with `with_reuse`. Keep answers in memory only.
- Do not set `temperature` on current models from either provider; they reject it. Use the fixed effort in `EFFORT_BY_DEPTH` (`app/services/llm.py`) instead. Only GPT-4 models get `temperature=0`.
- Select the model with `get_chat_model(provider, review_depth)`. Specialists share the selected model within a request and differ by prompt and schema.
- Log whether the LLM path or rule-based path ran. Use module loggers; do not log secrets, raw API keys, or full image payloads.
- Preserve the validate-then-review order. Specialist agents must not run on unvalidated input.
- Never use static rules to judge an architecture when AI is on. Never use OCR when AI is on. A failed image-reading or validation call returns HTTP 503. A failed specialist is "not assessed" and the others continue.
- Frontend output must keep using `escapeHtml()` before inserting API text into the DOM.
- Match existing public request/response fields unless the task is an intentional API change.

## Security

- **Never** read, print, log, or commit `.env` files or hardcoded secrets.
- Load credentials only through `app/config.py` / environment variables.
- The API currently has no authentication. Treat this as a local demo service.
- Reject non-architecture input before calling specialist LLMs.
- Do not send diagram images or review text to an LLM unless the LLM path is enabled.
- Keep hallucination controls intact: validation gate, structured schemas, grounded prompts, and mechanical aggregation.
- Do not weaken the rule-based validator just to make a sample request pass.
- Image uploads arrive as base64 JSON. Validate decode failures and keep OCR/LLM extraction from inventing architecture that is not in the image.
- Ask before adding new third-party dependencies to `pyproject.toml`.

## Testing

Run the automated suite with `USE_LLM_REVIEWS=false uv run python -m unittest discover -s tests`.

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

**Fix everything before a paid eval.** This is a strict rule. Before any `--live`, `--judge`, or `--judge-report` run:

1. List every known problem in the prompts, rules, labels, and scorer, including those seen in earlier reports.
2. Fix them all, or have the user agree to leave them. Settle labels that disagree with the rules.
3. Check the fixes for free first: unit tests, offline evals, and rescoring saved reports in `.cache/evals/`.
4. Tell the user what was fixed, what is still open, and the expected cost, then ask to run.

Skip steps 1 and 2 only when the user explicitly asks to run the eval anyway.

Run `uv run python -m evals` before and after changing validators, rules, or prompts. Do not edit labels just to raise a score. Diagrams live in `evals/datasets/diagrams/`; every image needs a `.mmd` file of the same name holding its source or a transcription, and every file must be used by a case. A person must approve new labels. Keep eval reports in `.cache/evals/` (the default for live runs), not `/tmp`. `--live`, `--judge`, and `--judge-report` make paid provider calls, so ask before using them.

Ask before adding `pytest` or other test tools to `pyproject.toml`.

## Definition of Done

A task is complete only when:

1. The change matches the architecture above: validate first, keep specialist boundaries, and never mix rules into an AI review.
2. New or modified behavior has corresponding tests in `tests/` when a test runner is available; otherwise the affected API/UI path has been exercised manually.
3. The app still imports and the changed review path works with rule-based mode (`USE_LLM_REVIEWS` unset/false).
4. No secrets were added to source, logs, or committed files.
