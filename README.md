# Mary Workflow 3.1 · VSP

Mary Workflow 是一套**轻量、与模型无关**的 agent 工作流：聚焦高自主开发、默认 VSP Git 协作、本机/跨服务器（Hub-and-Spoke）GPU & FPGA 实验编排，以及课程/论文/Notion 等独立领域工作流。旧版重型里程碑状态机、SDD 绑定、强行 bundle 锁定与繁琐的 JSON 账本已彻底移除。

**给结果和红线，不锁死执行路径。** 主线与子代理继承宿主配置，不修改模型、供应商或全局设置。程序退出、测试通过与科学结论分别如实汇报。

[安装与运行](#安装与运行) · [选择入口](#选择入口) · [VSP Git 规范](#vsp-git-规范) · [跨服务器编排](#跨服务器编排) · [命令速查](#命令速查) · [详细契约](#详细契约)

## 安装与运行

需要 **Python 3.10+、Git**，以及能读取技能文件、执行本地工具的 agent 宿主。核心脚本与集群编排仅依赖 Python 标准库（跨服务器依赖系统 `ssh`、`rsync`、`tar` 与可选远端 `tmux`；本机实验 runner 需 Linux `/proc`）。

```bash
mkdir -p ~/.codex/skills
git clone --branch shenby https://github.com/vsplabjy/mary-workflow.git ~/.codex/skills/mary-workflow
export MARY_WORKFLOW="$HOME/.codex/skills/mary-workflow"
```

本分支保留 VSP 服务器预设、Git 协作习惯和上海科技大学红色 Beamer 模板。正式论文汇报需要 `latexmk`、XeLaTeX、中文字体及 `mutool`（Ubuntu 的 `mupdf-tools`）、Poppler、ImageMagick、`jq` 和 `awk`。缺少工具时请补全依赖，保留 PDF 审查。

## 选择入口

| 当前任务 | 入口 | 执行方式 |
| --- | --- | --- |
| 日常开发、修 bug、文档/配置修改 | `/mw-quick` | 直接自主修改、运行相关检查、按 VSP Git 规范提交 |
| 较复杂改动前先对齐方案 | `/mw-plan` | 输出简洁 Markdown 方案（可按需存 `.mary-workflow/plan.md`） |
| 新对话接手已有项目 | `/mw-context` | 渐进式读 `AGENTS.md` / `CLAUDE.md` / `.mary-workflow/handoff.md` |
| 研究假设、对照实验、结果解读或预算内自主迭代 | `/mw-research` | 判断证据能支持什么，选择下一项实验 |
| 本机已定方案的实验 | `/mw-experiment` | 直接启动、观察、停止、对比指标，或基于 `exp/*` 分支小步试错 |
| 显卡紧张或跨多台 GPU/FPGA 服务器跑任务 | `/mw-cluster` | 从本地 Hub `komeijisuika` 统一探测、同步、启动、拉日志并中转产物 |
| 课程笔记、复习、论文、中文润色、Notion | 对应内容入口 | 独立直接执行 |

## 科研与经验复用

`/mw-research` 用于选择下一步。给定运行命令后可直接用 `/mw-experiment` 或 `/mw-cluster`。例如：

- `/mw-research 这几组结果能说明新模块有效吗？找出最便宜的反证实验，先不要跑。`
- `/mw-research 在已分配的卡上用 4 GPU 小时优化 AbsRel，仅允许改输入投影，固定数据划分与评估脚本。收益消失就停止。`

借鉴 [ARIS](https://github.com/wanshuiyin/Auto-claude-code-research-in-sleep) 的结论审查、[Compound Engineering](https://github.com/EveryInc/compound-engineering-plugin) 的经验复用和 [autoresearch](https://github.com/karpathy/autoresearch) 的固定评测思路。由宿主 AI 选择实验、核算总预算并判断是否继续。脚本只执行单次任务的超时限制，没有常驻调度器。

跨轮工作优先沿用项目记录。缺少记录时，在被忽略的 `.mary-workflow/` 下按需使用 `research.md` 记录实验与剩余预算，`lessons.md` 保存可复用的判断和失败经验，`handoff.md` 交接进度。正式阅读和汇报继续遵守 [Paper 契约](skills/paper/SKILL.md)。[查看 DeepSeek 对照任务](evals/README.md)。

## VSP Git 规范

开发与实验仓库默认遵循 [Git 协作契约](references/git-contract.md)（整理自 VSP 知识库 Git 多人协作与 GitLab 规范）：

- **自适应分支**：团队项目（存在 `develop`）采用 `main`（稳定保护）+ `develop`（联调）+ `feature/*`、`fix/*`、`exp/*`；双人简单库用 `main` + `feature/*`；个人脚本可在 `main`/个人分支小步提交。
- **放宽 AI 权限**：授权任务内 AI 可自主检查状态、维护 `.gitignore`、创建工作分支或 `git worktree`、精确 `git add -- <files>`、做原子化 Conventional Commit、推送工作分支（`feature/*`/`fix/*`/`exp/*`）、在工作分支本地解决合并冲突并起草 PR/MR。
- **底线红线**：禁止对 `main`/`develop` 等共享分支 `git push --force` 或绕过 PR/MR 直推；禁止未经确认合入 `main` 或强删未合并分支；禁止提交密码、令牌、私钥、数据集或大体积 checkpoint；禁止用破坏性 reset 覆盖用户未提交改动。

## 跨服务器编排

针对 **本地主机 `komeijisuika` 可 SSH 连通 `genesis`、`ark`、`enoch`、`shinar`（及 `eden`、`tubal`），但计算节点之间不能互通** 的星型拓扑（Hub-and-Spoke），使用 `scripts/mw_cluster.py` 从 `komeijisuika` 统一编排（[集群契约](references/cluster-contract.md)）：

```bash
# 1. 查看拓扑与内置 VSP 节点预设
python3 "$MARY_WORKFLOW/scripts/mw_cluster.py" nodes

# 2. 并行探测多台服务器的空闲 GPU / FPGA / 负载 / 磁盘
python3 "$MARY_WORKFLOW/scripts/mw_cluster.py" probe --table

# 3. 同步代码（优先 Git；未提交快速试跑用 rsync）
python3 "$MARY_WORKFLOW/scripts/mw_cluster.py" sync --node genesis --remote-dir '~/scratch/proj' --mode git --branch exp/v1
python3 "$MARY_WORKFLOW/scripts/mw_cluster.py" sync --node ark --remote-dir '~/scratch/proj' --mode rsync

# rsync 默认仅发送 Git 跟踪文件的当前内容，额外文件逐个指定 --include-file；建议先 sync --dry-run
# 4. 跨机后台启动（优先 tmux 托管，断开 SSH 不中断）
python3 "$MARY_WORKFLOW/scripts/mw_cluster.py" run \
  --node genesis --remote-dir '~/scratch/proj' --gpu 2,3 --sync rsync \
  -- python train.py --lr 1e-4

# 5. 在 Hub 统一查状态、看日志、停任务、比指标、或经 Hub 中转跨机产物
python3 "$MARY_WORKFLOW/scripts/mw_cluster.py" status
python3 "$MARY_WORKFLOW/scripts/mw_cluster.py" logs <run-id> --stream both --lines 80
python3 "$MARY_WORKFLOW/scripts/mw_cluster.py" stop <run-id>
python3 "$MARY_WORKFLOW/scripts/mw_cluster.py" compare <run-a> <run-b>
python3 "$MARY_WORKFLOW/scripts/mw_cluster.py" relay --from genesis:~/scratch/proj/ckpt --to ark:~/scratch/proj/ckpt --mode stream --compress
```

- 启动回执丢失时保留 run ID。先用 `status <run-id>` 核对，状态未明时不要重新启动。
- 节点间共享数据集优先直接读取 `/mnt/dataset`（`genesis`/`ark`/`enoch`/`eden` 共用 NAS），无需经由 Hub 搬运。
- 适合多卡/多机并行参数扫描、多 seed 实验与跨机流水线；需节点间直接互联的多机 NCCL DDP 不在此拓扑支持范围内。

## 命令速查

| 命令 | 用途 |
| --- | --- |
| `/mw-quick [请求]` | 直接完成开发、修复或配置改动，配合测试与 VSP Git 提交 |
| `/mw-plan [需求]` | 轻量规划方案、分支策略与验证步骤 |
| `/mw-context` | 渐进式读取或更新 `AGENTS.md` / `.mary-workflow/handoff.md` |
| `/mw-research [问题或目标]` | 比较证据、提出反证或消融、在授权预算内迭代 |
| `/mw-experiment [请求]` | 本机实验启动、状态、停止、对比与 `exp/*` 迭代 |
| `/mw-cluster [请求]` | 从 `komeijisuika` 探测并编排 `genesis`/`ark`/`enoch`/`shinar` 任务 |
| `/mw-learn` | Lecture 学习、slides、原始转写与课堂增量融合 |
| `/mw-exam`、`/mw-review` | 章节/考试复习、错题本、自测与模拟卷 |
| `/slide-learning` | 整理 Slide → Lecture 基础笔记 |
| `/mw-paper` | 论文阅读、总结、汇报和基于来源的问答 |
| `/mw-humanize [文本或路径]` | 润色中文，保留事实、语气、引用和确定程度 |
| `/mw-notion [请求]` | 读取或修改 Notion，检查 schema 并回读验证 |

## 详细契约

- [共享策略](references/task-policy.md)：轻量原则、流程选择与 AI 自主边界。
- [VSP Git 协作](references/git-contract.md)：默认分支流、放宽权限与底线红线。
- [跨服务器集群](references/cluster-contract.md)：`komeijisuika` Hub-and-Spoke 拓扑、同步、托管与中转。
- [本机实验](references/experiment-contract.md)：单机 Linux 后台实验运行记录与指标对比。
- [论文](skills/paper/SKILL.md) · [课程](skills/lecture-learning/SKILL.md) · [复习](skills/exam-review/SKILL.md) · [Notion](skills/notion/SKILL.md)：独立内容流程。

在本仓库维护技能后，执行：

```bash
python3 scripts/mw_surfaces.py
python3 scripts/mw_surfaces.py --check
python3 -m unittest discover -s tests
```
