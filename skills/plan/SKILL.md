---
name: plan
description: Produce a crisp, actionable implementation or experiment plan with zero state-machine ceremony. Use /mw-plan or when designing a multi-file change before editing code.
---

# Mary Plan

Shared rules: [task policy](../../references/task-policy.md) and [VSP Git contract](../../references/git-contract.md).

## Workflow

1. **Read targeted context**: check `AGENTS.md`, `CLAUDE.md`, or `.mary-workflow/handoff.md` if present, then inspect only the directly relevant source/config files. Check [relevant lessons](../context/SKILL.md) before proposing a prior approach. Avoid blind whole-repo scans.
2. **Clarify only blocking unknowns**: if critical requirements, resource targets, or irreversible choices are genuinely ambiguous, ask concise direct questions and wait; otherwise state reasonable assumptions upfront.
3. **Output a clear Markdown plan in chat** containing:
   - Goal & non-goals
   - Target files / modules and key design tradeoffs
   - Branch / Git plan per `references/git-contract.md` (e.g., `feature/*`, `fix/*`, or `exp/*`)
   - Concrete verification commands (`unittest`, `pytest`, build, or experiment dry-run)
4. **Optional persistence**: for multi-step or cross-session tasks, you may save the plan to `.mary-workflow/plan.md` (ensuring `/.mary-workflow/` is in `.gitignore`).
5. **Respect planning boundaries**: do not edit product files during a planning-only request. Once the user approves (or explicitly asked to plan and execute), proceed directly with `/mw-quick`, `/mw-experiment`, or `/mw-cluster`.
