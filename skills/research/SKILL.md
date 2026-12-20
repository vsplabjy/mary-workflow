---
name: research
description: Use /mw-research for a research question, result interpretation, ablation design or authorized autonomous trials. Reuse project lessons and choose the next informative test. Use experiment or cluster directly for an already specified run.
---

# Research with Mary

Follow the [shared policy](../../references/task-policy.md). Answer the actual question. Use only the steps that help. No mandatory plan, reviewer, new files or model switch.

- **Ground the question.** Look for relevant prior decisions and negative results via [context](../context/SKILL.md). State what would challenge the hypothesis. For literature, check original sources. Keep formal reading, summaries, slides and quizzes in [paper](../paper/SKILL.md).
- **Judge the evidence.** Trace numbers to runs. Compare like with like (split, evaluator, data, seed, compute and hardware where relevant). Separate observations from interpretation. Give the narrowest supported claim, strongest alternative explanation and a test that would distinguish them. Give the signed difference for the valid pair (percentage points for rates), not just the raw values. Exclude failed, stale or incomparable runs from rankings and explain why. A single seed cannot establish robustness.
- **Choose the next move.** Prefer the cheapest control, reproduction or ablation that could change the decision. Reuse valid baselines. Say what to do if the effect repeats or disappears. Price the full comparison, including missing controls. Skip unaffordable pairs and leave spare budget unused. If an improvement vanishes under a fair control, revise the hypothesis. Analysis or planning alone authorizes no launches or edits.

## When asked to iterate

Use the agreed metric, baseline, editable scope, protected evaluation and total budget. Ask only for missing blockers. Isolate changes on a VSP exp branch or worktree. Use [experiment](../experiment/SKILL.md) locally or [cluster](../cluster/SKILL.md) through the VSP Hub. Check active runs, reservations and USER_STOP before dispatch. Bound each run by remaining time. Count concurrent GPUs, failures and in-flight reservations against the total. Reconcile unknown launches before retrying.

Keep a short running record in the existing experiment log or ignored .mary-workflow/research.md for multi-trial work. Capture the question, change, run IDs, cost left, result and decision including failed attempts. Read it on resume and check live records. Stop on user stop, exhausted budget, unsafe uncertainty or no informative affordable test. Report best comparable result, limits and next decision. Save a [reusable lesson](../context/SKILL.md) only when future work would benefit.
