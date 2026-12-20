---
name: context
description: Read or update lightweight project context via AGENTS.md, CLAUDE.md, and .mary-workflow/handoff.md without repo scanning. Use /mw-context or when resuming work in a new session.
---

# Project context

Read [task policy](../../references/task-policy.md). Keep context progressive and minimal—read only what helps orient the task before opening targeted source files.

## Progressive read order

From the project root, inspect in order:
1. Repository-root `AGENTS.md` or `CLAUDE.md` (if present) for architecture, conventions, and commands.
2. `.mary-workflow/handoff.md` (if present) for recent changes, active run IDs, `USER_STOP` notices, decisions, and next steps.

Reading context never scans the entire repository and never authorizes resuming a stopped experiment or run.

## Lightweight handoff updates

- For cross-session continuity, write or update `.mary-workflow/handoff.md` in concise plain Markdown (calling `mw_runtime.ensure_workflow_gitignore` so `/.mary-workflow/` stays ignored).
- Record: active branch/commit, completed changes, verified checks, active or stopped run IDs (with `USER_STOP` if stopped), and concrete next steps.
- Never fabricate test passes or resume execution implicitly.

## Reuse lessons across sessions

Search the project's existing notes or `.mary-workflow/lessons.md` by topic when prior failures or decisions might change the approach. For ongoing trials also check the experiment log or `.mary-workflow/research.md`. Verify applicability against current code, hardware and run evidence. Prior notes never authorize work.

During authorized work, capture only a non-obvious fix, decision or negative result worth reusing. Update the matching note in place, marking superseded advice. One paragraph is enough: **when it applies → observation and evidence (commit, run ID or check) → what to do next time → when to recheck**. Keep temporary progress in handoff. Prefer the ignored local file for private details, ensure workflow ignores before writing, and omit credentials. Read-only requests stay read-only.
