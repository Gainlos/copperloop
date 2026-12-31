# Four-model study · halted at the circuit breaker

**Four models passed the revised tool check. The serial study stopped after two model sessions.** DeepSeek Flash reached the 6,000-token output cap twice on the E14 development board. Neither session produced a route for grading. Qwen, GLM and MiniMax have no formal observations in this run. There are no holdout results for the model arms, no pass@3 estimate and no basis for a model ranking.

[Plan](plan.json) · [First preflight](preflight-1.json) · [Revised preflight](preflight-2.json) · [Interrupted run](interrupted.json) · [Original five-model gate](../PREFLIGHT.md)

## Scope and admission

The opt-in `core4` cohort comprises `deepseek-flash`, `qwen4-max`, `glm-5.4` and `MiniMax/MiniMax-M4`. RedAtlas received no requests. Commit `9bd1307` fixed the study plan before preflight. The original five-model default remains available. Each cohort requires its own matching, fresh evidence.

The first preflight stopped on DeepSeek's second response. It had HTTP 200 and an `end_turn` stop marker but no usable text block. The receipt records two requests and one completed tool call. Commit `691a816` moved the second tool instruction after the map payload for the next four-model preflight. The resulting eight responses all completed normally. Each model issued `inspect_window` for both maps and then `propose_route`. Both operations were executed and checked against the trusted E14 view. The prompt order changed between these two checks. A single run cannot establish whether that change caused the recovery.

The preflight provides the exact actions to emit. In the study the model decides its own actions. The instruction order change applied only to the preflight. The formal prompt, solver, physical verifier, budgets, repeat count and circuit breaker stayed fixed.

## Formal execution

The planned 156 sessions comprised 12 local controls plus 144 model sessions, from three tasks × four models × two arms × two input modes × three repeats. The local controls completed first. Their recorded actions and grades match [the frozen controls](../controls.json).

| Session | E14 standalone input | Completed actions | Final HTTP response | Time |
| --- | --- | --- | --- | ---: |
| 13 | Direct maps | None | 200, `max_tokens`, no text | 26.691 s |
| 14 | MCP | `inspect_window` | 200, `max_tokens`, no text | 50.373 s |

The second consecutive runtime failure for the same model stopped the queue. **142 model sessions were never started.** Both attempted sessions ended before any submission, so neither has a geometric verdict. The three study responses reported 2,129 input and 12,057 output tokens, including two truncated responses. The ten preflight responses separately reported 5,890 input and 399 output tokens. Row-level counts only cover parsed responses. Use the allowlisted transport entries for the additional truncated usage and avoid double counting.

The interruption file contains the first 14 session records, the stop marker, KiCad version and sanitized response metadata. It references the adjacent plan. The [offline checks](../../../tests/test_eval_core4.py) reconstruct the sequence, compare controls, validate tool replies and recompute the breaker. With the pinned inputs and KiCad 10.0.8 installed, the test also rebuilds five distinct control routes. It makes no provider calls.

```sh
uv run pytest -q -rs tests/test_eval_core4.py
uv run copperloop eval plan --live --cohort core4 --out runs/new-plan
```

Planning has no provider side effects. Both commands below require separate authorization for live provider usage. Use a fresh directory for each check and study. The original tripped run cannot resume.

```sh
uv run copperloop eval preflight --live --cohort core4 --out runs/new-check
uv run copperloop eval run --live --cohort core4 --preflight runs/new-check --out runs/new-study
```
