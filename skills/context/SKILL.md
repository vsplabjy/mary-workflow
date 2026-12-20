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
