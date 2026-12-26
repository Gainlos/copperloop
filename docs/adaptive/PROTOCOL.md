# Adaptive placement retrieval · v0.5.9 study design

Fix these rules and the [execution order](protocol.json) before the live batch.
Use [v0.5.6 poses](../tradeoffs/summary.json) from the opposite brief and the
same placement, routing, scoring and retention rules as [v0.5.8](../study/README.md).
The earlier trials informed the design. Exclude their outcomes from the new estimates.

## Conditions and budget

- Run one DeepSeek Flash worker per task on P10 through P13. Each of four
  blocks contains empty, full, 70-point screening and adaptive retrieval.
  Use cyclic shifts of the order 0, 1, 3, 2 with a task offset. Each policy
  occurs once at each position and follows every other policy once per task.
- Freeze the first three prompts and tools. The adaptive policy changes the
  instructions, tools and information shown to the agent. Compare complete
  policies. This experiment cannot isolate any single change.
- Use a fresh chat and candidate pool per trial. Allow three measured proposals,
  seven model requests, six tool calls and 30,000 tokens per trial. Stop on
  passing all hard checks with at least 75 points. Retain the best measured
  feasible score. Count execution errors as failure at zero. No selective reruns.

## Policy

The host verifies and scores the source pool before any target trials. The
adaptive model sees an anonymous summary of the best untried prior. It may
start globally, request one candidate, or defer retrieval. A prior already
matched or beaten by a measured target score is unavailable.

An already passing candidate can be reused or refined. For a near miss,
allow refinement only when the gap to 75 plus 20% of any score drop from
the source objective is at most three points per remaining attempt after
reserving one for recovery. Recheck the allowance after each submission.
The coefficients are engineering assumptions. Never copy a failing pose.
On any unsuccessful attempt anchored to history, retire the prior and its
child. With budget left, the next submission must be an unanchored global
search. The agent picks its parameters. This costs a normal submission.

## Analysis

The primary comparison is adaptive versus full history. Include empty and
fixed screening as contemporaneous controls. Pair by task and block. Report
pass-rate and score changes, pass-to-fail losses, fail-to-pass gains, tokens,
submission counts, retrieval, attempted transfer, misses and successful recovery.
Resample whole blocks within each task 10,000 times with seed 58. Report
descriptive 95% percentile intervals, including degenerate ones. Keep strata
with and without a prior reaching the fixed 70-point threshold separate too.

Use a separate scripted failure scenario to exercise recovery independent
of how frequently the model invokes it. This check contributes no observations
to the model study. The same board and four briefs were used in development.
No claims of generalization to unseen boards follow from these measurements.
