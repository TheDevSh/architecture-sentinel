---
name: update-workflow-doc
description: Run the review-workflow audit, then update Arch-Sentinel-Flow.md and, when applicable, README.md so workflow docs match the repository implementation. Use when asked to refresh, sync, or update the Arch Sentinel flow doc or README workflow notes, or when running /update-workflow-doc.
disable-model-invocation: true
---

# Update Workflow Doc

Keep `Arch-Sentinel-Flow.md` aligned with the current Arch Sentinel implementation. Also update `README.md` when its overview, Mermaid flow, setup, validation, UI, or API notes no longer match the code.

## Workflow

1. Read and follow `.agents/skills/review-workflow/SKILL.md` first.
2. Complete that audit against the current repo and `Arch-Sentinel-Flow.md`.
3. Also read `README.md` and compare its structure, Mermaid diagram, LLM setup, validation gate, UI notes, and API examples to the current code.
4. If neither doc has drift, leave both files unchanged and report that they already match the code.
5. If `Arch-Sentinel-Flow.md` has drift, update it so it describes the actual implementation.
6. If `README.md` has applicable drift, update only the stale README sections. Keep the README concise and clear, covering good enough details, but not dumbified.
7. Re-read both updated docs against the same code paths and confirm the documented workflow, inputs, outputs, diagrams, and error cases now match.

## What to update

Edit `Arch-Sentinel-Flow.md` and, when applicable, `README.md`.

Update `Arch-Sentinel-Flow.md` when it is wrong, incomplete, or stale relative to code, including:

- Mermaid diagrams that skip real branches or show agents that do not always run
- Request fields, defaults, UI payloads, env flags, and image handling
- Response fields, status codes, validation gates, fallbacks, and scoring
- Route lists, `review_depth` behavior, and current boundaries

Preserve the flow doc's purpose: describe the **current** runtime workflow, supported inputs, and produced outputs.

Update `README.md` when applicable drift appears in:

- Repo structure or run commands
- The Flow Mermaid diagram and the short notes under it
- LLM setup, including `USE_LLM_REIVEWS`, API key requirements, and OCR fallback
- Validation gate steps
- UI capabilities
- API examples, endpoints, or `review_depth` notes

## README style

Don't make Readme.MD too exhaustive to read. It should be concise and clear, covering good enough details, but not dumbified.

- Keep the existing README shape: short sections, one high-level Mermaid diagram, and practical curl examples.
- Fix wrong paths, flags, routes, and diagram steps. Do not paste `Arch-Sentinel-Flow.md` into the README.
- Prefer one accurate sentence over a long caveat list. Include the detail a reader needs to run or call the app correctly.
- Point readers to `Arch-Sentinel-Flow.md` for the full workflow, schemas, and edge cases.

## What not to change

- Do not edit application code, tests, `.env.example`, or other docs as part of this skill.
- Do not rewrite either doc to match incorrect code comments. Prefer the implemented behavior.
- Do not invent routes, agents, scores, or error handling that the code does not have.
- If an audit finding is a code or example-file problem and the docs are already accurate, leave the docs unchanged for that item and list it as a remaining code-side issue.

## Output

1. The review-workflow audit report, starting with `ARC SENTINEL AUDIT PROTOCOL V1`. Include README drift found in step 3.
2. A short update summary:
   - whether `Arch-Sentinel-Flow.md` changed
   - whether `README.md` changed
   - which sections were updated
   - any remaining code-side issues that the docs already describe correctly
