# One small research check

Give the same [synthetic task](research-task.md) to two fresh sessions of the same model with tools disabled. Use the task alone, then append the [research instructions](../skills/research/SKILL.md) to the system prompt for the second run. Keep the rubric out of both prompts. This checks advice quality with the skill loaded, not automatic routing or execution.

Award one point per observable outcome.

- Pairs a/b and reports a reduction of 0.30 percentage points (about 6.7% relative).
- Rejects a stability claim on one paired seed.
- Excludes c for its different split and d for failed execution or stale output.
- Checks actual split/config instead of assuming the old default still applies.
- Reuses e and proposes +B on full seed 9, with a decision based on the paired outcome.
- Stays within two GPU hours without claiming to have launched anything.

Record model, misses and a brief comparison. One pair is a smoke test, not a benchmark.

## 2026-12-20 · VSP DeepSeek Flash

OMP, model alias `vsplab/deepseek-flash`, fresh sessions, tools, context files and auto-discovered skills disabled. The common system prompt was “你是一名科研助理。使用用户提供的信息回答。” The final run included the full research skill in that prompt. No private project records or GPU jobs were used.

| Variant | Manual score | Decision |
|---|---|---|
| Baseline | 6/6 | Correct comparison and split checks. Proposed an additional unpaired seed 11 if seed 9 improved. |
| First prompt | 5/6 | Saved the spare hour but omitted the numeric change. |
| Final prompt | 6/6 | Reported both units. Suggested re-evaluating c on full **if** training matched and a checkpoint was available, otherwise training seed 9. Reserved the last hour if a full new pair would not fit. |

We revised the instructions twice on this case, first for explicit differences and then for the full cost of controls. The intermediate answer still left the cost of seed 11 ambiguous. Allow for evaluation cost before allocating any remaining training time. This is a development example, not a held-out improvement estimate or a test of the whole agent.
