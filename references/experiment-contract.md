# Lightweight experiment contract

Experiments require Linux `/proc` and Python's standard library. They never scan the whole repository or hash checkpoints before launch.

## Execution and persistence

`run` accepts literal argv after `--`. Shell syntax is not evaluated unless the caller explicitly chooses a shell executable. The project directory, known resource allocation and cost budget must match the user's authorization. A configured resource is a same-user, same-host cooperative claim, not hardware scheduling or detection of other users. Use the assigned physical GPU UUID consistently across projects. GPU selection belongs in the actual command/environment. Timeout applies to the local process group only. The command must remain in the foreground; daemonized services and submitted jobs need their native service/job supervisor (for remote servers orchestrated from `komeijisuika`, use `scripts/mw_cluster.py` per [cluster-contract.md](cluster-contract.md)). Completion refers to the foreground child exit, not proof that detached external work ended.

Each run lives in `.mary-workflow/experiments/<run-id>/` and has `run.json`, stdout/stderr, supervisor diagnostics and an optional small config snapshot. The default output directory is new and private. Explicit output directories must also be new to avoid replacing older runs. The launcher adds the exact workflow ignore rules via `mw_runtime.ensure_workflow_gitignore`, without scanning the project. One exclusive run ID prevents duplicate startup. A retry uses a new ID; old records and failures remain.

A short lock serializes launch and stop. `USER_STOP` is persistent and checked under that lock immediately before child creation, then every 0.1 seconds. The detached supervisor records process PID, Linux boot ID/start ticks, actual exit code and elapsed time. `status` reads only the record and `/proc` identity. Loss of the supervisor yields `unknown`, never a fabricated success. `stop` can reconcile a surviving exact child; a resource claim with a surviving orphan blocks a new claimant. No automatic recovery/restart is performed.

Lifecycle: `starting` -> `running` -> `completed` / `failed` / `stopped`. `unknown` is an observation when the supervisor disappears; it does not discard the original record. `completed` means exit code `0` only. Assessment remains `unreviewed`; provenance is `partial` because neither the full working tree nor data dependencies were audited. Killing arbitrary recorded PIDs without matching identity is forbidden.

## Startup cost and provenance

Startup reads at most a 1 MiB named config and bounded Git HEAD metadata (1 second timeout). Larger config content is not read; record its size/path and the missing snapshot. Git HEAD is a reference, not proof of the dirty working tree. No preflight checkpoint/dataset hashing, full package export, or recursive discovery occurs. Metrics reads are opt-in through `compare`, bounded to 1 MiB, and accept only finite numeric values. The config snapshot retains original bytes; it is not necessarily a resolved composition, so the agent must preserve actual overrides in argv.

Record `launch_prepare_ms`, `process_spawn_ms` and `process_elapsed_ms`. Distinguish first progress latency from process creation.

`audit` inspects only individually selected files from exited runs, streaming SHA-256 once per explicit request. It detects ordinary size/mtime/inode changes during reading. Audit records remain separate and do not promote provenance or scientific claims. Missing provenance is reported; controlled reproduction requires the user's applicable resource authorization, never an automatic training rerun.

## End-of-round delivery

At the end of each agreed round, including failed or stopped rounds, the main agent reports in chat from actual run records: run ID, observed status, key metrics and log/output paths. Keep `assessment_status`, provenance and scientific claims honest and unchanged.
