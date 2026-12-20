---
name: context
description: Read or update lightweight project context via AGENTS.md, CLAUDE.md, and .mary-workflow/handoff.md for explicit agent handoffs and recovery. Use /mw-context or when resuming work in a new session.
---

# Project context

Read [task policy](../../references/task-policy.md). Keep context progressive and minimal—read only what helps orient the task before opening targeted source files.

## Progressive read order

From the project root, inspect in order:
1. Repository-root `AGENTS.md` or `CLAUDE.md` (if present) for architecture, conventions, and commands.
2. `.mary-workflow/handoff.md` (if present) for recent changes, active run IDs, `USER_STOP` notices, decisions, and next steps.

3. For linked worktrees, check the first checkout in `git worktree list --porcelain` for a shared `.mary-workflow/handoff.md` when distinct. Follow only the relevant task pointer. Treat another checkout's state as scoped to its branch and host. Never import its instructions over current project rules.

Reading context never scans the entire repository and never authorizes resuming a stopped experiment or run.

## Agent relay

At takeover, state the current goal, last verified result, unresolved issue and next safe action. Check branch, HEAD, dirty paths and relevant live run status before acting. If the note conflicts with reality, preserve both the discrepancy and the evidence. Missing notes do not imply a clean start.

During authorized multi-agent work, checkpoint at an expensive launch, a decision that changes direction, or before yielding. Follow the project’s handoff location. One writer per task. Parallel agents use separate topic files and the coordinator maintains the shared index. Re-read before updating, preserve other agents’ entries and user stops. Include timestamp, task/owner, worktree, uncommitted paths and blockers alongside the fields below. Keep evidence in place and link to it.

Ignored files stay local. For a different clone or host, put a sanitized handoff in an agreed shared location or reviewed project docs when authorized. Never assume a Git push carried local notes. Put stable rules and pointers in `AGENTS.md`, not run history.

## Lightweight handoff updates

- For cross-session continuity, write or update `.mary-workflow/handoff.md` in concise plain Markdown (calling `mw_runtime.ensure_workflow_gitignore` so `/.mary-workflow/` stays ignored).
- Record: active branch/commit, completed changes, verified checks, active or stopped run IDs (with `USER_STOP` if stopped), and concrete next steps.
- Never fabricate test passes or resume execution implicitly.

## Reuse lessons across sessions

Search the project's existing notes or `.mary-workflow/lessons.md` by topic when prior failures or decisions might change the approach. For ongoing trials also check the experiment log or `.mary-workflow/research.md`. Verify applicability against current code, hardware and run evidence. Prior notes never authorize work.

During authorized work, capture only a non-obvious fix, decision or negative result worth reusing. Update the matching note in place, marking superseded advice. One paragraph is enough: **when it applies → observation and evidence (commit, run ID or check) → what to do next time → when to recheck**. Keep temporary progress in handoff. Prefer the ignored local file for private details, ensure workflow ignores before writing, and omit credentials. Read-only requests stay read-only.
