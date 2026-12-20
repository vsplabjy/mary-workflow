# Cross-Server Hub-and-Spoke Cluster Contract

This contract governs multi-server GPU and FPGA job orchestration using `scripts/mw_cluster.py` (Python 3.10+ stdlib + system `ssh`/`rsync`/`tar`). It enforces a strict **Hub-and-Spoke (Star) topology** so scarce compute resources across VSP servers can be utilized seamlessly without inter-server connectivity.

## Hub-and-Spoke Topology

```text
            +----------------------------------------+
            |  Hub (Control Plane): komeijisuika     |
            |  - Probes GPUs/FPGAs/disk in parallel  |
            |  - Holds canonical .mary-workflow/     |
            |    cluster/runs/<run-id>.json          |
            |  - Relays code & spoke-to-spoke files  |
            +----+--------+--------+--------+--------+
                 |        |        |        |  SSH / rsync (one-way from Hub)
                 v        v        v        v
             genesis     ark     enoch    shinar   (eden, tubal, custom...)
           (No spoke-to-spoke SSH; no spoke-to-hub callback)
```

- **Hub (Control Plane)**: Local workstation `komeijisuika` (configurable via `hub` in `cluster.json`), assumed to be the **only** host able to SSH into all target compute nodes.
- **Spokes (Compute Nodes)**: `genesis`, `ark`, `enoch`, `shinar` (plus `eden`, `tubal`, or any custom `~/.ssh/config` host alias).
- **Hard Invariant**: Spokes **cannot** SSH to each other and **cannot** initiate connections back to the Hub. All probing, code sync, job launching, log tailing, stopping, metric reading, and spoke-to-spoke artifact relay MUST be initiated and orchestrated from the Hub.
- **Direct-on-spoke invocation**: If the agent is running directly inside a spoke (e.g., an SSH session on `genesis`), treat local single-host execution normally (`scripts/mw_experiment.py`) and inform the user that cross-spoke dispatch or artifact relay must run from `komeijisuika` (while code can still sync through GitLab and shared datasets through `/mnt/dataset`).

## VSP Server Profiles & Storage Etiquette

Refer to [VSP Servers Overview](https://vsplab.cn/kb/servers/overview/) for current host allocations:

| Node | Compute | Recommended fast workspace | Shared NAS / notes |
| --- | --- | --- | --- |
| `genesis` | 6 × RTX 5090 (32 GB) | `~/scratch` (NVMe), `/datasets` | `/mnt/dataset` (NAS), `~/cold` (archive); SSH `genesis.vsplab.cn:22112` |
| `ark` | 4 × RTX 3090 (24 GB) | `~/scratch` (NVMe) | `/mnt/dataset` (NAS), `~/cold`; **512 GiB home quota** — avoid large logs/checkpoints in `~` |
| `enoch` | 4 × RTX 4090 (24 GB) | `/lv01` or `/lv02` approved dir (or `~`) | `/mnt/dataset` (NAS; distinct from `/mnt/datasets`); SSH `enoch.vsplab.cn:22` |
| `eden` | 1 × RTX 4090 (24 GB) | `~` (4 TB NVMe) | `/mnt/dataset` (NAS), `/mnt/archive`; SSH `eden.vsplab.cn:22` |
| `tubal` | 4 × AMD MI50 (32 GB, ROCm `gfx906`) | `~` (shared root/opt) | CUDA-only jobs do not run; Vivado/Vitis & ASIC containers; SSH `tubal.vsplab.cn:22` |
| `shinar` | Alveo U250 & U50LV (FPGA) | `~` (2 TB NVMe) | `xrt-smi examine`; non-interactive bash needs `source /opt/xilinx/setup_shinar.sh`; confirm card booking before flashing |

Shared-server rules:
1. Always probe GPUs/FPGAs, system load, and disk space before dispatching heavy runs.
2. Only terminate your own processes (`mw_cluster.py stop` checks the recorded wrapper and process group).
3. Never fill system `/` or `ark`'s home quota with checkpoints; write large outputs to fast scratch (`/scratch`, `/lv01`, `/lv02`).

## Four Sync & Relay Patterns

1. **Git-first code sync (Preferred for reproducibility)**: Commit working changes on a `feature/*` or `exp/*` branch per [git-contract.md](git-contract.md), push to GitLab/GitHub, and run `mw_cluster.py sync --mode git` so each spoke fetches and checks out the exact commit SHA (or uses a clean branch).
2. **Hub-to-Spoke rsync**: `sync --mode rsync` and `run --sync rsync` send tracked regular working files, including unstaged edits. Name extra files individually with repeatable `--include-file`. Outside Git only named files are eligible. Default filters exclude Mary records, common credentials and caches. Inspect `sync --dry-run` for sensitive tracked data. This selective copy skips symlinks and does not remove stale files. Prefer a fresh directory or exact Git checkout for comparisons. Explicit artifact push/pull/relay are separate operations.
3. **Shared NAS datasets**: When running across `genesis`, `ark`, `enoch`, and `eden`, read shared datasets directly from `/mnt/dataset` (or `/datasets` on `genesis`) instead of copying datasets through the Hub.
4. **Spoke-to-Spoke Artifact Relay (`relay`)**: Because Spoke A cannot talk to Spoke B, transfer checkpoints or build artifacts through the Hub:
   - `--mode stream`: streams `ssh A tar | ssh B tar` via Hub memory with zero Hub disk footprint (checks both remote exit codes).
   - `--mode staged`: performs a resumable two-hop `rsync --partial` through a temporary Hub staging directory.

## Detached Execution, Persistence & Honest Scope

- **Hub manifests**: Every run is recorded exclusively at `.mary-workflow/cluster/runs/<run-id>.json` (already gitignored by `/.mary-workflow/`).
- **Lost replies**: Before SSH dispatch the Hub saves a unique launch ID. An ambiguous reply leaves a queryable run. Check `status <run-id>` before any retry. A missing or mismatched launch ID cannot establish an outcome. No automatic restart.
- **Source**: `local_commit` describes the Hub. New records use `remote_commit` (also `git_commit`) and `remote_dirty` from the spoke at launch. Missing Git metadata stays null, including on a fresh rsync destination. Older manifests used `git_commit` for the Hub. No field proves data or environment identity.
- **Spoke runner**: `mw_cluster.py run` writes a self-contained Bash wrapper `run.sh` into `<remote_dir>/.mary-cluster/<run-id>/`, exports `MARY_RUN_ID`, `MARY_OUTPUT_DIR`, and `CUDA_VISIBLE_DEVICES` (when `--gpu` is set), honors `USER_STOP`, captures `stdout.log` / `stderr.log`, records `pid` and `pgid`, and atomically writes `exit_code` and `ended_at`.
- **Detached launchers**: Prefers `tmux` (`mw-<run-id>` session) so runs survive SSH disconnects and the user can attach interactively (`ssh <node> -t "tmux attach -t mw-<run-id>"`); automatically falls back to `nohup setsid` when `tmux` is absent.
- **Honest status semantics**: `status` queries remote evidence. If SSH is unreachable, it preserves/reports `unreachable` observation and **never** fabricates completion. Process exit `0` sets `execution_status: "completed"` while leaving `assessment_status: "unreviewed"` until metrics/artifacts are inspected.
- **Workload boundary**: Designed for multi-server parallel sweeps, ablations, multi-seed runs, and cross-host pipelines (e.g., train on `genesis`/`enoch`, evaluate on `ark`, compile/run FPGA on `shinar`). Tightly coupled multi-node NCCL DDP requires direct inter-node networking and is **not** supported across isolated spokes.
- **Security**: Never embed passwords, tokens, or SSH private keys in `cluster.json` or run records. Rely on `~/.ssh/config` public-key auth (`BatchMode=yes`).
