---
name: experiment
description: Start, observe, stop, compare, or iterate settled-method experiments without pre-launch repository hashes. Use /mw-experiment locally, or route to /mw-cluster when GPUs are scarce across genesis/ark/enoch/shinar.
---

# Mary experiments

Shared rules: [task policy](../../references/task-policy.md) and [VSP Git contract](../../references/git-contract.md).

## Choose local vs. cross-server

- **Local host** (single server where you already are): read [experiment contract](../../references/experiment-contract.md) and use `scripts/mw_experiment.py`.
- **Cross-server / scarce GPUs / multi-host sweeps** (from Hub `komeijisuika` to `genesis`, `ark`, `enoch`, `shinar`, `eden`, `tubal`): load [cluster skill](../cluster/SKILL.md) and [cluster contract](../../references/cluster-contract.md) and use `scripts/mw_cluster.py` instead of pretending a local PID owns remote work.

## Start promptly (local runner)

Reuse the agreed method, command, configuration, inputs, output convention, resource allocation and budget. Skip repository/checkpoint SHA-256, full tests, and pre-launch ceremony. Check only named config/input paths, actual resource conflicts, `USER_STOP`, and duplicate run IDs.

```bash
python "$MARY_WORKFLOW/scripts/mw_experiment.py" run --config configs/train.yaml --resource GPU-actual-uuid --timeout 3600 -- python train.py --config configs/train.yaml
```

- `--` passes literal argv; `--output-dir` must be a new directory (`MARY_RUN_ID` and `MARY_OUTPUT_DIR` are exported).
- `--resource` coordinates same-user Mary runs on this host; GPU selection belongs in the command/env (`CUDA_VISIBLE_DEVICES`).
- Report run ID, observed status, and log/output locations immediately; keep detached runs alive after the turn ends.

## Autonomous experiment loops (when authorized)

When the user asks to iterate or optimize an experiment within a budget (inspired by `autoresearch`):
- Isolate on an `exp/<topic>` Git branch per `references/git-contract.md`.
- Run bounded trials, compare real finite metrics via `compare`, keep commits that improve verified metrics, and revert or branch away from regressions cleanly.
- Never exceed compute/time budgets, ignore `USER_STOP`, or commit datasets/large checkpoints to Git.

## Observe, stop, compare, audit

- `status <run-id>` / `list`: inspect small records and log tails as needed; preserve `USER_STOP`.
- `stop <run-id>`: persist `USER_STOP`, terminate the exact recorded process group, preserve logs.
- `compare <run-id> ...`: read finite JSON scalars (`<output-dir>/metrics.json` or `--metrics-file`); verify configs, splits, and budgets before making claims.
- `audit <run-id> --artifact <file> ...`: optional post-exit SHA-256 integrity record for selected files.

Keep `assessment_status: unreviewed` until metrics and artifacts are evaluated. Report all observed outcomes, metrics, and log paths concisely in chat.
