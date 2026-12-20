---
name: cluster
description: Orchestrate multi-server GPU/FPGA jobs from local hub komeijisuika to SSH spokes (genesis, ark, enoch, shinar) without spoke-to-spoke connectivity. Use /mw-cluster or when GPUs are scarce and work spans multiple servers.
---

# Mary Cluster (Hub-and-Spoke)

Read [cluster contract](../../references/cluster-contract.md) and [VSP Git contract](../../references/git-contract.md). Use `scripts/mw_cluster.py` from the local Hub (`komeijisuika`). Spokes (`genesis`, `ark`, `enoch`, `shinar`, `eden`, `tubal`) cannot SSH to one another; route every probe, sync, launch, log check, stop, and spoke-to-spoke relay through the Hub.

## Quick Workflow

1. **Check topology / config (first time or custom hosts)**:
   ```bash
   python "$MARY_WORKFLOW/scripts/mw_cluster.py" nodes
   python "$MARY_WORKFLOW/scripts/mw_cluster.py" init-config   # optional project/global overrides
   ```
2. **Probe free GPUs / FPGAs / disk across servers in parallel**:
   ```bash
   python "$MARY_WORKFLOW/scripts/mw_cluster.py" probe --table
   python "$MARY_WORKFLOW/scripts/mw_cluster.py" probe --nodes genesis ark enoch shinar
   ```
3. **Sync code cleanly** (prefer Git on a working/exp branch; use `rsync` for rapid local iteration):
   ```bash
   python "$MARY_WORKFLOW/scripts/mw_cluster.py" sync --node genesis --remote-dir '~/scratch/my-proj' --mode git --branch exp/ablation
   python "$MARY_WORKFLOW/scripts/mw_cluster.py" sync --node ark --remote-dir '~/scratch/my-proj' --mode rsync
   ```
4. **Launch detached jobs across available nodes/GPUs** (literal argv after `--`):
   ```bash
   python "$MARY_WORKFLOW/scripts/mw_cluster.py" run \
     --node genesis --remote-dir '~/scratch/my-proj' --gpu 2,3 --sync rsync \
     -- python train.py --lr 1e-4
   ```
   For `shinar` FPGA runs, pass `--env "source /opt/xilinx/setup_shinar.sh"` and inspect `xrt-smi examine` before flashing.
5. **Monitor, tail logs, stop, compare metrics, or relay artifacts**:
   ```bash
   python "$MARY_WORKFLOW/scripts/mw_cluster.py" status
   python "$MARY_WORKFLOW/scripts/mw_cluster.py" logs <run-id> --stream both --lines 80
   python "$MARY_WORKFLOW/scripts/mw_cluster.py" stop <run-id>
   python "$MARY_WORKFLOW/scripts/mw_cluster.py" compare <run-a> <run-b>
   python "$MARY_WORKFLOW/scripts/mw_cluster.py" relay --from genesis:~/scratch/my-proj/ckpt --to ark:~/scratch/my-proj/ckpt --mode stream --compress
   ```

## Operating Rules

- For rsync code sync use tracked working files plus explicit `--include-file path` entries only. Check `sync --dry-run` first. Use fresh directories when stale files might affect an experiment.
- Reconcile missing acknowledgements by run ID with `status`. Never blindly relaunch. Check the observed remote revision and dirty flag before comparing. For budgeted research decisions see [research](../research/SKILL.md).
- Report observed status, node, GPU assignment, run ID, log/output paths, and `attach_cmd` honestly in chat.
- If a spoke is unreachable over SSH, report the failure; never fabricate `completed` or passing metrics.
- If running directly inside a spoke instead of `komeijisuika`, execute locally with `mw_experiment.py` and inform the user that cross-spoke dispatch/relay requires running from the Hub.
- Multi-node NCCL distributed training requiring inter-node sockets is unsupported on isolated spokes; use independent runs, sweeps, or pipeline stages instead.
