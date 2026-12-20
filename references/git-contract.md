# VSP Git Collaboration Contract (Default)

All development and research code repositories follow VSP Lab's Git and GitLab collaboration conventions by default ([Git Collaboration Guide](https://vsplab.cn/kb/tools/git-collaboration/), [GitLab Collaboration](https://vsplab.cn/kb/servers/gitlab/)). This contract replaces over-restrictive Git prohibitions with high AI autonomy on working branches and strict guardrails on shared history and secrets.

## Adaptive Branching Model

Inspect `git branch -a`, `git remote -v`, and `.gitignore` before making changes, and match the repository's existing layout:

| Repository pattern | Branch layout | Merge & push path |
| --- | --- | --- |
| **Team / ongoing / lab repo** (when `develop` exists) | `main` (stable, protected, always buildable/runnable) + `develop` (integration) + short working branches (`feature/<name>`, `fix/<name>`, `docs/<name>`, `exp/<name>`) | Branch from latest `develop` (`git switch develop && git pull --ff-only && git switch -c <branch>`), push working branch, PR/MR into `develop`; release `develop` -> `main` after integration |
| **Two-person / simple shared repo** (GitHub Flow) | `main` + `feature/*` / `fix/*` / `exp/*` | Branch from latest `main`, push working branch, PR/MR into `main` |
| **Solo small project / personal experiment scripts** | `main` directly (or personal branch such as `shenby`) | Commit cleanly in small steps; open `exp/*` or `feature/*` branches for risky refactors or parallel experiment series |

## Relaxed AI Autonomous Permissions

Within an authorized task, the agent (and workers operating inside isolated branches or `git worktree`s) may execute these Git operations without asking repeated permission:

1. **Inspect state**: `git status`, `git diff`, `git log`, `git branch -a`, `git remote -v`, `git fetch --prune`.
2. **Maintain `.gitignore`**: ensure build artifacts (`build/`, `__pycache__/`, etc.) and exact workflow-only directories (`/.mary-workflow/`, `/.mary-workflow-worker/`, `/.mary-research/`, `/.vspi/`) are ignored before generating local records, without untracking existing tracked files or broadly ignoring product `reports/`, `outputs/`, `docs/`, or `openspec/`.
3. **Create and switch working branches or worktrees**: create `feature/<name>`, `fix/<name>`, `docs/<name>`, or `exp/<name>` branches (or `git worktree`s) for isolated feature work, bug fixes, parallel subagents, or experiment sweeps.
4. **Stage explicitly, check, and make atomic commits**:
   - Stage explicit file paths with `git add -- <files>` (never blind `git add -A` that risks picking up datasets, checkpoints, logs, or secrets).
   - Run `git diff --cached --check` and the relevant compile/lint/unit checks before committing.
   - Use concise Conventional Commit messages (`feat(scope): ...`, `fix(scope): ...`, `docs(scope): ...`, `chore(scope): ...`, `exp(scope): ...`).
5. **Push working branches**: push `feature/*`, `fix/*`, `docs/*`, `exp/*`, or personal working branches (`git push -u origin HEAD`) for PR/MR review or cross-server code synchronization.
6. **Resolve merge conflicts locally on the working branch**:
   - Run `git fetch origin && git merge origin/develop` (or `origin/main` in 2-branch repos).
   - Inspect conflict markers (`<<<<<<<`, `=======`, `>>>>>>>`), integrate both sides cleanly, run `git diff --check` plus actual build/test verification, then `git add -- <files> && git commit --no-edit && git push`.
   - Use `git merge --abort` to back out safely if a merge becomes tangled.
7. **Clean recovery and branch hygiene**:
   - Use `git stash push -m "..."` / `git stash pop` for temporary switches, `git branch -d` + `git fetch --prune` for already-merged local branches, and `git revert <sha>` to undo a pushed bad commit without rewriting history.
8. **Draft or open PR/MR**: target `develop` in 3-branch repos (or `main` in 2-branch repos), summarizing what changed and what verification ran (with actual command results). Provide the PR/MR URL to the user.

Subagents or workers using isolated branches or `git worktree`s may commit locally on their assigned working branch; the main coordinator remains responsible for final branch integration and delivery.

## Hard Safety Redlines

The following actions remain **strictly forbidden** without explicit user confirmation:

1. **No force push on shared branches**: never run `git push --force` or `git push --force-with-lease` on `main`, `develop`, or teammates' branches.
2. **No direct pushes to protected/shared branches**: never push directly to shared `main` or `develop`; integrate through PR/MR unless the repository is explicitly a solo repo with no branch protection and user agrees.
3. **No unapproved merge to `main` or forced deletion of unmerged branches**: never merge a PR/MR into `main` or run `git branch -D` / `git push origin --delete` on unmerged work unless explicitly authorized.
4. **No secrets, credentials, or bulk binary data in Git**: never commit passwords, API tokens, SSH private keys, personal identity records, raw datasets, or large checkpoints. If a credential is ever committed by mistake, stop immediately, warn the user to revoke/rotate the affected credential, and coordinate history cleanup per [VSP GitLab policy](https://vsplab.cn/kb/servers/gitlab/).
5. **No destructive resets of user work**: never run `git reset --hard`, `git checkout -- .`, or `git clean -fd` across a dirty working tree containing uncommitted changes you did not verify as disposable.

## VSP GitLab & Lab Specifics

- **Network & authentication**: [VSP GitLab](https://gitlab.vsplab.cn/) requires campus network or school VPN. SSH clone URLs specify their own Git user, host, and port; do not confuse compute server SSH accounts/ports with GitLab SSH access.
- **Datasets & large artifacts**: store datasets on approved shared storage (such as NAS `/mnt/dataset`) rather than committing them to Git; record dataset paths and setup steps in repository docs.
- **Cross-server synchronization**: prefer pushing a clean `exp/*` or `feature/*` commit to GitLab/GitHub and checking out that exact commit SHA on remote compute nodes for reproducible runs; use direct `rsync` from the local hub when iterating rapidly before committing.
