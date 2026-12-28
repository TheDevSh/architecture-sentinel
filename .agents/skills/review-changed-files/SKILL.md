---
name: review-changed-files
description: Review Arch Sentinel staged, unstaged, untracked, and branch diffs for bugs, security issues, regressions, missing tests, architecture-rule breaks, and performance risks. Use when asked to review local edits, staged changes, a branch diff, or when running /review-changed-files.
disable-model-invocation: true
---

# Review Changed Files

Review changes in read-only mode. Do not edit project files unless explicitly asked. Read `AGENTS.md` before judging architecture or security findings.

## Scope

1. Determine the review mode:
   - Local edits: unstaged + staged + untracked files
   - Branch review: commits on the current branch versus its upstream or default base
2. Detect the branch base with `git rev-parse --abbrev-ref --symbolic-full-name @{upstream}` when that exists. Otherwise use `origin/main` if present, then `main`.
3. Collect changed files with all of:
   - `git diff --name-only`
   - `git diff --cached --name-only`
   - `git ls-files --others --exclude-standard`
   - `git diff --name-only <base>...HEAD` for branch reviews
4. Read the actual hunks with `git diff`, `git diff --cached`, and `git diff <base>...HEAD`. For untracked files, read the new file contents. Treat a deleted path plus a similar untracked path as a possible rename.
5. If there are no staged, unstaged, untracked, or branch changes, stop and report that there is nothing to review.
6. Read surrounding callers, schemas, routes, and tests only for context.
7. Skip generated files, lockfiles, and vendor code. Flag them if they appear in the diff. If `.env` or another secret file is in the diff, flag it and do not print its contents.

## Checks (in priority order)

- **Correctness:** Logic bugs, edge cases (`null`/empty/zero/negative), off-by-one errors, unhandled rejections, race conditions, broken imports after renames or deletes.
- **Arch Sentinel workflow:** Validate first with `review_prep.prepare_or_reject()`. Specialist agents must not run on unvalidated input. Keep specialist boundaries and `agent.review(DesignReviewRequest) -> DesignReviewResponse`. Keep LLM fallback to rules. Keep `/full` aggregation mechanical. Do not change the public API shape, including `review_depth=deep`, without a reason. Do not weaken the rule-based validator just to make a sample pass.
- **Security & data:** Input validation, image decode handling, secrets, and backwards compatibility. Do not send diagram text or images to an LLM unless `llm_enabled()` is true. Frontend API text must go through `escapeHtml()` before DOM insertion. This API currently has no auth layer; flag new sensitive behavior that assumes authentication exists.
- **Sensitive logging:** Logs may record which path ran (LLM vs rule-based), counts, scores, and validation pass/fail. Flag logs, prints, or exception traces that include secrets, `.env` values, raw API keys, full image payloads or base64, `diagram_text`, request `context`, full request/response bodies, OCR or vision-extracted text, prompts, or raw LLM output.
- **Performance:** Extra LLM calls, repeated model construction, unbounded image/OCR work, hot-path sync I/O, and accidental O(n²) loops.
- **Tests & contracts:** Missing coverage for changed behavior, type-safety regressions, and public request/response field drift. `pytest` is not a project dependency yet. Prefer focused tests under `tests/` that do not need `OPENAI_API_KEY`. If no runner exists, require evidence that the affected API/UI path was exercised and that rule-based mode still imports: `USE_LLM_REIVEWS` unset/false, then `uv run python -c "from app.main import app"`. Non-mutating verification commands are allowed. Do not make live OpenAI calls.

## Severity

- **Critical / Must fix:** Breaks review correctness, skips validation, leaks secrets, API keys, or full image payloads in logs or source, crashes a request path, or ships a rename/delete that leaves the app unimportable.
- **Warning / Should fix:** Likely bug, fallback/API/UI regression, missing coverage for changed behavior, an incomplete change set such as an untracked replacement file, or logs of diagram text, context, OCR/vision output, prompts, or raw LLM responses.
- **Nit:** Clarity, small consistency issues, or low-risk maintainability problems.

## Output format

Start with the review mode and the files reviewed. If there are no findings, say so.

Then group findings by severity. For each item include `file:line` (or the deleted/untracked path), why it matters, and a concise fix. Omit empty sections. End with residual risk: paths not verified, and whether rule-based import/review still needs a manual check.
