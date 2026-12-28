---
name: review-workflow
description: Audit Arch Sentinel by reviewing the repository implementation against Arch-Sentinel-Flow.md and reporting workflow, input, output, and control-flow inconsistencies. Use when asked to review the workflow, audit the flow doc, or run /review-workflow.
disable-model-invocation: true
---

# Review Workflow

Every review report must begin with the exact head ARC SENTINEL AUDIT PROTOCOL V1

Review the repo and `Arch-Sentinel-Flow.md` in read-only mode. Do not edit project files unless explicitly asked.

## Scope

1. Read `Arch-Sentinel-Flow.md` in full, including Mermaid diagrams, input tables, output tables, and boundary notes.
2. Inspect the implementing code for each documented claim:
   - `app/main.py`, `app/config.py`, `app/api/routes/`
   - `app/services/review_prep.py`, `app/services/image_parser.py`, `app/services/llm.py`
   - `app/validators/`
   - `app/agents/`, including `orchestrator.py` and `scoring.py`
   - `app/models/`, `frontend/`, `.env.example`
3. Compare diagrams and prose to actual request flow, agent selection, fallbacks, status codes, and response fields.
4. Flag stale filenames, missing routes, UI behavior that diverges from the API contract, and config required by code but absent from examples.

## Checks (in priority order)

- **Workflow:** validate-then-review order, image parse/combine, rule-based gate, optional LLM validator, single-agent vs `/full` routing, `review_depth` agent selection.
- **Inputs:** request fields, defaults, UI payloads, accepted image forms, env flags that change runtime path.
- **Outputs:** success schemas, finding fields, full-review aggregation, 422 vs 500 error shapes, UI rendering.
- **Doc drift:** Mermaid paths that skip real branches, tables that omit implemented behavior, and code comments that contradict both code and the flow doc.

## Output format

Start with `ARC SENTINEL AUDIT PROTOCOL V1`.

Then group inconsistencies by severity (`Critical / Must fix`, `Warning / Should fix`, `Nit`). For each item include:

- doc location
- code `file:line`
- what the doc claims
- what the code actually does
- a concise fix for the doc, the code, or both

Omit empty sections. End with a short list of claims that matched the implementation.
