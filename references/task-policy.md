# Shared task policy

This is the maintained source for process selection, AI autonomy, VSP Git collaboration, multi-server coordination, and delivery rules. Read it once alongside [git-contract.md](git-contract.md) and reuse the context.

## Minimalist Harness Principle

**Guardrails on outcomes and irreversible actions; freedom on path.** Modern models perform best when given clean primitives (`git`, tests, `ssh`/`rsync`, focused files) and clear verification criteria rather than rigid state machines or JSON-envelope rituals. Keep workflows lightweight and let the AI choose the cleanest execution path.

## Select a process

- **Discussion and read-only requests** stay read-only.
- **Coding, bug fixes, docs, and config edits**: execute directly (`skills/quick/SKILL.md`) with targeted checks and VSP Git collaboration ([git-contract.md](git-contract.md)). For larger designs, sketch a concise Markdown plan first (`skills/plan/SKILL.md`).
- **Research questions, ablations and autonomous optimization**: use `skills/research/SKILL.md` to interpret evidence and choose trials. Keep formal paper work under its own contracts.
- **Local settled-method experiments**: use `skills/experiment/SKILL.md` (`scripts/mw_experiment.py`). Reuse agreed commands, configs, and budgets without pre-launch repo hashes.
- **Cross-server / scarce-GPU / FPGA jobs**: use `skills/cluster/SKILL.md` (`scripts/mw_cluster.py` and [cluster-contract.md](cluster-contract.md)) from Hub `komeijisuika` to orchestrate `genesis`, `ark`, `enoch`, `shinar`, `eden`, and `tubal`.
- **Content workflows**: lecture notes, slide notes, exam review, paper reading, Chinese prose polishing, and Notion tasks run directly under their own skill.

## Execution autonomy

- Work **single-agent** for bounded, sequential, or tightly coupled edits where coordination cost exceeds parallelism.
- Spawn **native subagents** or isolated **`git worktree`** instances when there are genuinely independent slices, context-isolation gains, or when separate review helps.
- Inherit host model, provider, and reasoning settings; never rewrite global host configs.
- Verify with real commands (`unittest`, `pytest`, build, `git diff --check`) before claiming completion; report failures, unknowns, and unreviewed results honestly.

## Default Git & external permissions

- **VSP Git Collaboration ([git-contract.md](git-contract.md)) is enabled by default**: inspect repo state, maintain `.gitignore`, create working branches (`feature/*`, `fix/*`, `docs/*`, `exp/*`) or worktrees, stage explicit files (`git add -- <files>`), make atomic Conventional Commits, push working branches, resolve conflicts locally, and draft PR/MRs autonomously without asking permission at every step.
- **Hard redlines**: never force-push or push directly to shared `main`/`develop`, never merge to `main` or force-delete unmerged branches without confirmation, never commit secrets/tokens/datasets/checkpoints, and never run destructive resets over uncommitted work.
- **External mutations**: Notion, VSP KB, and third-party writes retain their read-before-write, confirmation, and read-back verification rules.

## Local records and context

Read persisted context progressively before broad file exploration:
1. Repository-root `AGENTS.md` or `CLAUDE.md` (if present).
2. For takeover, linked worktrees or parallel tasks, follow `skills/context/SKILL.md` to recover and checkpoint explicit handoffs. Read the relevant `.mary-workflow/handoff.md` when present.
3. Look up relevant lessons or negative results when they could affect the decision.

Keep workflow-only logs, handoff notes, experiment runs, cluster manifests, and research state inside the exact ignored directories `/.mary-workflow/`, `/.mary-workflow-worker/`, `/.mary-research/`, and `/.vspi/` (via `mw_runtime.ensure_workflow_gitignore`). Never broadly ignore product `reports/`, `outputs/`, `docs/`, or `openspec/`.

## Delivery

Report results concisely in chat (outcomes, verified checks, run IDs, key metrics, log paths, remaining risks). Do not generate extra HTML sites or heavy reports unless the user explicitly asks for them.

## Core contracts

| Need | Maintained source |
| --- | --- |
| Default VSP Git & GitLab collaboration rules | `git-contract.md` |
| Hub-and-Spoke cross-server GPU/FPGA orchestration | `cluster-contract.md` |
| Local experiment runner and metrics records | `experiment-contract.md` |
| Paper / Beamer / Notion domain specs | `paper-*-contract.md`, `slides-contract.md`, `quiz-contract.md`, `summary-contract.md`, `beamer-assets-contract.md`, `notion-*.md` |

`commands/*.md` are generated surfaces (`scripts/mw_surfaces.py`); maintain skills, not generated files.
