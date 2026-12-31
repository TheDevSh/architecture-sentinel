# Architecture Sentinel

Multi-Agent Architecture Review

## Objective

Arch Sentinel helps developers get a first-pass review of a system design. It accepts pasted diagram text, an image, checked image text, or a combination of those, and validates the input before running specialist reviews for design, security, cost, availability, and resiliency. Each review returns a score, findings, and recommendations. The cost review points out design choices that waste money; it does not estimate spending, and it needs AI review to be on.

The results are a starting point for human review.

## What this project showcases

- **Multi-agent orchestration:** LangGraph runs specialist reviews in parallel and combines findings, recommendations, and scores without a second LLM pass.
- **LLM integration:** LangChain and Pydantic produce structured findings. Each review can use OpenAI or Claude.
- **Validation and fallbacks:** The app checks diagram formats, then checks that the input is an architecture before specialist review. AI does this and the review when it is on; static rules do both when it is off. With AI off, local RapidOCR reads images. Cost has no useful keyword rules, so it is reported as not assessed instead.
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
│   ├── services/               LLM client, image parsing, answer cache, validate-or-422 gate
│   ├── standards/              architecture standards per specialist
│   ├── validators/             format gate; LLM check (AI on) or rules (AI off)
│   ├── config.py               environment settings and LLM flags
│   └── main.py                 FastAPI entry point and static UI hosting
├── docs/                       cloud architecture guidelines
├── evals/                      labelled datasets and offline or live scoring
├── frontend/                   demo UI (index.html, app.js, styles.css)
├── images/                     UI screenshots and screencast
├── scripts/                    shared process checks for the local server scripts
├── tests/                      validation, provider routing, and startup tests
├── .env.example               example environment settings
├── .gitignore
├── .python-version
├── AGENTS.md                   contributor guide
├── Arch-Sentinel-Flow.md       current runtime workflow
├── Evaluations.md              eval coverage, cost, and results
├── LICENSE
├── QnA.md                      design rationale
├── README.md
├── RunningCost.md              estimated cost of a review at each depth
├── pyproject.toml              project metadata and dependencies
├── start.sh                    start the local server in the background
└── stop.sh                     gracefully stop the local server
```

## Flow

```mermaid
flowchart LR
    API[FastAPI endpoint] --> GATE[Validate input]
    GATE --> ONE[Single specialist]
    GATE --> ORCH[Orchestrator graph]
    ORCH --> DES[Design agent]
    ORCH --> SEC[Security agent]
    ORCH --> COST[Cost agent]
    ORCH --> AVAIL[Availability agent]
    ORCH --> RESL[Resiliency agent]
    DES --> AGG[Aggregator node]
    SEC --> AGG
    COST --> AGG
    AVAIL --> AGG
    RESL --> AGG
    ONE --> RESP[Review response]
    AGG --> RESP
```

- Validate first — format check, image reading if needed, then the architecture check. Specialists do not run on invalid input.
- Single-concern routes — `/design`, `/security`, and `/cost` call one agent and skip the graph.
- Full review — `/full` fans out by `review_depth`. Basic runs design and security; Standard and Deep run all five.
- State — shared object passed between nodes (diagram text, context, each agent's results).
- Aggregator — merges findings, computes an overall score, builds the final summary.

## Key Libraries Used

- LangGraph - Orchestrates parallel agents + aggregation results from each agent.
- LangChain - Powers LLM reasoning inside each specialist agent

## Provider setup

With AI review on, set `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, or both in `.env` or
in the process environment. The app refuses to start if AI is on and neither is set.
The page offers only the providers that have a key. Startup does not call either one.

```bash
cp .env.example .env
# Fill in OPENAI_API_KEY, ANTHROPIC_API_KEY, or both in .env.
# To enable LLM reviews, set USE_LLM_REVIEWS=true.
```

Choose the provider and depth on the page, or send `provider` (`openai` or
`anthropic`) and `review_depth`. Together they pick the model for specialist reviews,
image reading, and the architecture check:

| Depth | OpenAI (default) | Claude |
|---|---|---|
| **Basic** | `gpt-6-luna` | `claude-haiku-5-5` |
| **Standard** (default) | `gpt-6.1-terra` | `claude-sonnet-5-6` |
| **Deep** | `gpt-6.2-sol` | `claude-opus-5-6` |

Replace any of them with `OPENAI_MODEL_BASIC`, `OPENAI_MODEL_STANDARD`,
`OPENAI_MODEL_DEEP`, `ANTHROPIC_MODEL_BASIC`, `ANTHROPIC_MODEL_STANDARD`, or
`ANTHROPIC_MODEL_DEEP`. Choose models that support structured outputs and images.

### Thinking level

Each depth uses a fixed thinking level (reasoning effort) for every AI call: reading
images, checking the architecture, and all specialists. It is the same for both providers.

| Depth | Thinking level |
|---|---|
| **Basic** | `low` |
| **Standard** | `medium` |
| **Deep** | `medium` |

To change it, edit `EFFORT_BY_DEPTH` in `app/services/llm.py` and restart the app. It is
not read from `.env`. Use `low`, `medium`, or `high`: a higher level usually gives more
careful answers, but is slower and costs more.

Current models use this instead of `temperature`, which they reject. GPT-4 models are the
exception: they get `temperature=0` and no thinking level.

### AI calls per review

With AI on, a full Standard or Deep review of pasted text makes **6 AI calls**. An
uploaded image adds one more.

| Stage | AI calls | When |
|---|---|---|
| 1. Read the image | 1 | Only if you upload an image |
| 2. Check that it is an architecture | 1 | Always |
| 3. Specialists, in parallel | 5 | Design, security, cost, availability, and resiliency |
| 4. Merge findings and score | 0 | Plain code, no AI |

| Review | Pasted text | With an image |
|---|---|---|
| Full, Basic (design and security only) | 3 | 4 |
| Full, Standard or Deep | 6 | 7 |
| Single specialist, any depth | 2 | 3 |

- If stage 2 decides the input is not an architecture, the specialists do not run.
- Text in an unsupported format is rejected before any AI call.
- Repeated input makes no new calls (see below). With AI off, there are none at all.
- If a call fails for a temporary reason, the provider's library may retry it, which
  can add requests.

### What each depth covers

| Depth | Areas in a full review | Model | Use it for |
|---|---|---|---|
| Basic | Design and security | Lightest | A quick first look |
| Standard | Design, security, cost risks, availability, and resiliency | Stronger | Most reviews |
| Deep | The same areas and checks as Standard | Strongest, at about twice the cost | Complex designs |

For a single-area review, depth changes only the model.

See [RunningCost.md](RunningCost.md) for the estimated cost of a review at each depth.

### Repeated reviews

The same input with the same provider and depth reuses its earlier AI answers, so it
gives the same result at no extra cost. The result says when it is repeated. To ask the
AI again, tick **Fresh review only** on the page or send `"fresh": true`.

Answers are kept in memory only: the last 64, or about ten full reviews. They are lost
when the app restarts, and everyone using the same running app shares them. Failed
calls are never reused.

### What runs with AI off and on

`USE_LLM_REVIEWS` switches between static rules and AI. They are never mixed.

| Step | AI off | AI on | If the AI call fails |
|---|---|---|---|
| Check the text format | Built-in check | Built-in check | Does not use AI |
| Read an image | Local OCR: words, not arrows | AI model | HTTP `503`, no review |
| Check that it is an architecture | Static rules | AI model | HTTP `503`, no review |
| Design, security, availability, and resiliency | Keyword rules | AI model | Not assessed, no score |
| Cost risks | Not assessed | AI model | Not assessed, no score |

If one specialist fails, the others still finish. The app never switches provider by itself.

### Why OCR wasn't enough

OCR reads words, but not arrows, and in an architecture diagram the connections matter
most. For `Client -> API -> Database`, OCR returns only the three names. That causes
three problems:

- **No connections:** reviewers cannot see what calls what, so they cannot check data
  flow, bottlenecks, or circular dependencies.
- **No grouping:** OCR does not show which boxes are inside a VPC, region, or private
  subnet.
- **Messy text:** labels can be split, misread, or out of order, and icons without labels
  are lost.

An AI model sees the whole picture and can write out the connections, so it reads images
when AI is on. It still makes mistakes: in a three-image test, GPT-4o found only about
half of the connections. That is why the page asks you to check the text before the
review. The current models have not been tested on images yet.

The model for the chosen provider and depth reads the image, so Basic uses a lighter
model than Deep. An image is read once. If you change the provider or depth afterwards,
the page tells you and offers to read it again.

### Specialists per depth

On `/full`, Basic runs design and security; Standard and Deep run all five
specialists. Single-concern reviews always run one specialist at the selected depth.

## Validation gate

Before specialist agents run, every review request goes through:

1. **Format gate** (when `diagram_text` is provided) — pasted text must be Mermaid flowchart/C4, PlantUML, Graphviz DOT, or arrow notation such as `Client -> API Gateway -> Service`
2. **Image parsing** (if `diagram_image_base64` is provided) — the vision model extracts architecture text when AI is on, and local OCR does when it is off. If the AI call fails, the request returns HTTP `503`; OCR does not step in. Image-only uploads skip the text format gate. The web page first calls `POST /api/v1/reviews/read-image`, shows the text for you to correct, and sends the result as `image_text`, so the image is read only once. API clients can do the same or send the image directly.
3. **Architecture check** — with AI on, the model alone decides. If that call fails, the request returns HTTP `503`; rules do not step in. With AI off, a rule-based validator checks that the boxes are recognizable, connected parts of a software system and rejects code-like input. The words it knows are in `app/validators/vocabulary.py`

Invalid diagrams return HTTP `422` and specialist LLMs are not called.

## Evaluations

`evals/` scores the validation gate and the specialists against labelled diagrams.
See [Evaluations.md](Evaluations.md) for what is covered, the expected cost per model, and results.

### Which models have been tested

| Depth on OpenAI | Architecture check | Known problems found | False alarms |
|---|---|---|---|
| Basic (`gpt-6-luna`) | 34/34 | 92% (34/37) | 0% (0/86) |
| Standard (`gpt-6.1-terra`) | 34/34 | 97% (77/79) | 4% (7/180) |

Each is one run over the project's own labelled cases, so treat them as a guide. The Basic
run is from before severity levels were fixed for common problems. **Deep and all Claude models are supported but have not been
evaluated.** To take the project further, run the evals on them first, and check for newer
models and prices.

```bash
uv run python -m evals                       # rules only: offline, free, ignores USE_LLM_REVIEWS
uv run python -m evals --verbose             # also list findings that matched no label
uv run python -m evals --complexity rich    # only some review cases; also --format and --case ID
uv run python -m evals --live --depth deep   # real provider calls; costs money
uv run python -m evals --live --judge        # also check each finding against the input; costs more
uv run python -m evals --judge-report report.json   # judge a saved run; only judge calls cost money
```

- **Validation accuracy:** diagrams correctly accepted or rejected.
- **Recall:** labelled issues that the specialist reported.
- **False alarms:** issues reported even though the diagram or context addresses them.
- **Unlabelled:** findings that no label covers. These need human judgment.
- **Read from images:** component names and connections that match the image's `.mmd` source.
  *Reversed* arrows were read backwards, and *not drawn* ones are not in the source. The
  match is strict: skipping a queue between two services counts as a missed connection.

With `--judge`, a model from the other provider labels every finding: the
other provider's Standard model. Verdicts are
*grounded*, *omission* (the input is silent), *unsupported* (an invented fact), or
*contradicted*. The ungrounded rate counts the last two. The judge can be wrong, so
read its reasons before acting on the rate. `--judge-report` leaves the saved file
unchanged and writes the verdicts to a new one.

Live and judged runs are saved to a new file in `.cache/evals/`, which git ignores. Use
`--output report.json` to choose another place or to save an offline run. `--min-accuracy`, `--min-recall`,
`--max-false-alarms`, and `--max-ungrounded` (0 to 1) make the command exit with status 1 when missed.
A live run also fails if any model call failed or if a judge call failed.

The review cases range from four-box arrows to designs with more than 20 components, across
backend, data, ML, AI, agentic, mobile, IoT, on-premise, and hybrid systems. Inputs are
arrow notation, Mermaid (flowchart and C4), PlantUML (component and sequence), Graphviz,
images, and text plus image. The `booking-*` cases are one design in six formats with the
same labels, so a score difference between them comes from the format alone.

The report breaks scores down by complexity, format, and system type. For images it also
shows how many component names were read correctly, which separates a misread image from a
weak review. Rules mode reads images with OCR; `--live` uses the vision model.

Cases live in `evals/datasets/`. Longer diagrams and images are in `evals/datasets/diagrams/`,
where each image has a `.mmd` file of the same name with the Mermaid source it was drawn from, or a transcription of it.
Findings are matched to labels by the regexes in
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
- Add optional context, such as traffic or data sensitivity
- Upload a diagram image (`.png`, `.jpg`, `.jpeg`, `.webp`, `.gif`, or `.svg`; the browser converts SVG to PNG), then check and correct the text read from it
- Choose review type (`full`, `design`, `security`, `cost`)
- See what each depth covers, then choose one (`basic`, `standard`, `deep`)
- Choose OpenAI or Claude when AI is on, and tick **Fresh review only** to skip reused answers
- See which model ran, what the review understood, how it was done, what it looked for, and the findings that followed
- Download the findings as a CSV file

### Check results

| Label | Meaning |
|---|---|
| Issue found | There is a problem, listed under Findings |
| No issue found | The diagram or context shows this is handled |
| Mentioned | Only with AI off: the input brings this up, but keyword rules cannot tell whether it is done well |
| Not assessed | The review could not judge this, usually because the input does not say enough. It can also mean the check does not apply, or it needs AI and AI was off or failed. It is neither a problem nor a pass, and does not lower the score |

### Severity levels

The page shows this guide above the findings. Each reviewer has its own detailed rules in `app/prompts/`.

| Level | Meaning |
|---|---|
| Critical | Serious harm in normal use, or from one likely failure or attack: data is open to anyone, lost, or corrupted, or cost has no limit. Missing sign-in is always Critical |
| High | One likely failure, mistake, or stolen password could stop a main flow or expose sensitive data. For cost, a main expense clearly does not fit the workload |
| Medium | Only part of the system is affected, or something else has to go wrong first. Also used when an arrow in the diagram looks wrong. For cost, a clear saving |
| Low | A minor weakness or small saving, or a detail that may only be missing from the diagram |

Each reviewer starts at 100 and loses points for every finding: 10 for Critical, 7.5 for High, 5 for Medium, and 2.5 for Low. The overall score is the average of the reviewers that gave one. Any Critical finding limits the score to 50, and any High finding limits it to 75, so a high score cannot hide a serious problem.

### After a review

A person decides what each finding means:

- **False alarm:** download the CSV and mark it in your own report. If the diagram left something out, add it to the context and review again.
- **Real problem:** fix the architecture, update the diagram, and review again.

AI findings can vary a little between runs, so check that the specific problem is gone, not only that the score went up.

## API examples

### Home

```bash
curl http://localhost:8000/api/
```

### Review response

Every review response includes an `overview` that explains the findings:

| Field | Meaning |
|---|---|
| `review_method` | `llm`, `rules` when AI is off, or `none` when nothing was assessed |
| `model` | Configured model that wrote the findings, or `null` when only rules ran |
| `understanding` | What the review understood from the input |
| `approach` | How the review was done, step by step |
| `checks` | What each specialist looked for, with `issue_found`, `no_issue`, or `not_assessed`. With AI off, `mentioned` replaces `no_issue`: rules can see a topic but not judge it |
| `conclusion` | What the checks led to |
| `standards` | Title and source links for every standard the findings cite |

Each finding lists the IDs it falls short of in `standards`. They come from
`app/standards/*.json`, one file per specialist, based on the AWS, Azure, and Google Cloud
well-architected frameworks. To change what a specialist looks for, edit its file; the prompt
picks it up at the next start. A check with no `sources` is this project's own.

[Cloud architecture guidelines](docs/architecture-guidelines.md) compares the three frameworks side by side.

`score` is `null` when a specialist could not assess the design. That happens for cost without AI review, and for a keyword review that found no stated problem. `overall_score` leaves it out.

On `/full`, each entry in `agent_results` also has its own `overview`.

### Health check

```bash
curl http://localhost:8000/health/
```

### Review API status

```bash
curl http://localhost:8000/api/v1/reviews/
```

`GET /api/v1/reviews/options` lists providers that have a key. `POST /api/v1/reviews/read-image` reads an image so the text can be checked before review. See [Arch-Sentinel-Flow.md](Arch-Sentinel-Flow.md) for those request and response fields.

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
    "review_depth": "standard"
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
    \"context\": \"Public e-commerce checkout API\",
    \"review_depth\": \"standard\"
  }"
```

You can also send both `diagram_text` and `diagram_image_base64`; the image extraction is appended to the text.

Valid `review_depth` values are `basic`, `standard`, and `deep`.
