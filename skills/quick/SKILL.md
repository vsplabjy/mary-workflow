---
name: quick
description: Complete a development task, fix, or document/config edit directly with high AI autonomy, real verification, and default VSP Git workflow. Use /mw-quick or for routine engineering tasks.
---

# Direct work

Shared rules: [task policy](../../references/task-policy.md) and [VSP Git contract](../../references/git-contract.md).

Read `AGENTS.md` / `CLAUDE.md` or `.mary-workflow/handoff.md` first if present, then inspect the relevant files directly. For recurring problems, reuse and update [project lessons](../context/SKILL.md). Make the authorized change with full autonomy over implementation path—work solo for coupled edits, or use native subagents / `git worktree` when a clean parallel split genuinely helps. Ask only for material scope or irreversible resource decisions that cannot be inferred.

## Verify and ship cleanly

- Run the smallest meaningful checks affected by the change (`unittest`, `pytest`, build, `git diff --check`, etc.). Never weaken tests or hide failures; report actual commands and observed outcomes in chat.
- Follow `references/git-contract.md` by default: inspect branch topology (`main` vs `develop` + `feature/*` vs solo branch), ensure `.gitignore` covers build/workflow artifacts, branch cleanly (`feature/*`, `fix/*`, `docs/*`) when appropriate, stage explicit paths (`git add -- <files>`), make clean atomic commits, and push working branches when helpful. Strictly honor shared-branch (`main`/`develop`) and secret redlines.
- Update `.mary-workflow/handoff.md` only when cross-session continuity matters; report results concisely in chat.
