# Repeated placement study · v0.5.8

The design below was fixed locally before this batch. v0.5.7 informed the
screening threshold. Its outcomes are excluded from this study.

- Freeze the [v0.5.6 proposals](../tradeoffs/summary.json) and the v0.5.7
  scoring rules, tools, prompt and solver. Import from the opposite brief only.
  Each worker rebuilds its history once. Each call gets a fresh pool and chat.
- Run DeepSeek Flash on P10 through P13, six blocks per task. Each block
  contains one empty, one full and one screened pool in a scheduled order.
  Use each permutation once per task. Run one worker per task. The repeat
  number labels a block of nearby calls. It does not fix model randomness.
- Screen historical candidates at 70 under the target rubric. The pass
  threshold remains 75 with all hard checks met. Allow three submissions,
  seven model requests, six tool calls and 30,000 tokens per trial.
- Count all 72 scheduled trials, including model errors as failures with
  score zero. No outcome-based retries. Keep the best feasible round.
  Record measured submissions, reported tokens and elapsed seconds.
- Compare each memory condition against empty and screened against full.
  Primary outcome is paired change in pass rate. Report pass-to-fail
  losses and fail-to-pass gains, raw and conditional on baseline outcome.
  Secondary measures include mean score, within-task sample variance,
  attempts and token usage. Keep joint passes and joint failures visible.
- For descriptive 95% intervals resample complete blocks with replacement
  within each task, keeping task weights fixed. Use 10,000 draws and seed 58.
  Also report the subset where screening leaves a nonempty pool and the
  empty subset separately. Pool membership is fixed before each call.
- These are repeated measurements on one board. They describe variability
  for these briefs and cannot establish performance on unseen boards.
  A narrow interval can simply reflect a small number of observed outcomes.
