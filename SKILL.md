---
name: mary-workflow
description: Lightweight project development, VSP Git collaboration, and single/multi-server experiment workflow with high AI autonomy. Use /mw-quick for direct edits, /mw-plan for lightweight plans, /mw-context for handoff and lessons, /mw-research for research decisions and bounded auto-research, /mw-experiment for settled-method runs, and /mw-cluster for Hub-and-Spoke multi-server GPU/FPGA jobs. Also routes /mw-learn, /mw-exam, /mw-paper, /mw-notion and /mw-humanize.
---

# Mary Workflow

Mary Workflow is a **lightweight, model-agnostic** agent workflow built on minimalist harness principles: **hard guardrails on outcomes and irreversible safety redlines, full AI autonomy on execution path**.

## Shared policy

Read [task-policy.md](references/task-policy.md) and [git-contract.md](references/git-contract.md) once, then load only the relevant skill. For multi-server GPU/FPGA work from Hub `komeijisuika`, also read [cluster-contract.md](references/cluster-contract.md). Report results concisely in chat.

## Routing

Work from the user's project root. Load only the relevant skill:

### Engineering & Compute

| Request | Skill | Result |
| --- | --- | --- |
| `/mw-quick`, coding, bug fixes, docs/config edits | `skills/quick/SKILL.md` | direct autonomous edits, targeted checks, VSP Git workflow |
| `/mw-plan`, design before coding | `skills/plan/SKILL.md` | concise Markdown plan in chat (optional `.mary-workflow/plan.md`) |
| `/mw-context`, new session handoff | `skills/context/SKILL.md` | progressive `AGENTS.md` / `CLAUDE.md` / `.mary-workflow/handoff.md` |
| `/mw-research`, hypotheses, ablations, research decisions | `skills/research/SKILL.md` | evidence, limitations, next test or authorized bounded trials |
| `/mw-experiment`, local settled-method runs | `skills/experiment/SKILL.md` | immediate run, status, stop, compare, or autonomous `exp/*` loop |
| `/mw-cluster`, scarce GPUs or multi-server GPU/FPGA jobs | `skills/cluster/SKILL.md` | Hub-and-Spoke (`komeijisuika` -> `genesis`/`ark`/`enoch`/`shinar`) probe, sync, run, relay |

### Independent Content Entries

| Request | Skill | Result |
| --- | --- | --- |
| `/mw-learn` | `skills/lecture-learning/SKILL.md` | Slide to Lecture, raw transcript, classroom additions |
| `/mw-exam`, `/mw-review` | `skills/exam-review/SKILL.md` | chapter/exam review, self-tests, Mistake Log |
| `/slide-learning` | `skills/slide-to-lecture/SKILL.md` | source-grounded slide notes |
| `/mw-paper` | `skills/paper/SKILL.md` | independent research state, reading, summary, slides, quiz |
| `/mw-humanize`, `humanizer-zh`, Chinese prose polishing | `skills/humanizer-zh/SKILL.md` | natural wording with facts, voice, and evidence preserved |
| `/mw-notion` | `skills/notion/SKILL.md` | schema-aware external operations with read-back |

For precise image/PDF crops load `skills/roundtrip-screenshot/SKILL.md` when needed.

## Independent scenes

Paper state remains `paper_state_schema: 1` under `.mary-research/papers/`. Course learning, exam review, and Notion operations follow their own domain checklists and read-back rules directly.

## Generated surfaces

`commands/*.md` are generated from `skills/*/SKILL.md`. Run `python scripts/mw_surfaces.py --check` to detect drift, or omit `--check` to regenerate. Do not hand-edit `commands/*.md`.
