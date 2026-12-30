# Five-model study · transport failures dominate

**Only 1 of 180 model sessions submitted a trace.** The verifier accepted it. One other session exhausted its four actions without submitting. The remaining 178 sessions ended in runtime errors. No ranking of routing ability, model families or MCP perception is supported by these observations.

The [plan](plan.json) was frozen at `3c7303d`. It covers three projects × two arms × two input modes × five models × three independent repeats. Twelve deterministic control sessions precede the 180 model sessions. All scheduled records are in [summary.json](summary.json), including failures. Runs were resumed in batches. No failed session was replaced. Use the [reproduction commands](README.md) to inspect per-board metrics, trajectories and archived gates.

## Session outcomes

| Model | Effort requested | Sessions | Parsed actions | Submissions | Passes | Mean seconds | Tokens from parsed responses |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| deepseek-flash | max | 36 | 30 | 0 | 0 | 9.12 | 22,362 |
| qwen4-max | medium | 36 | 18 | 0 | 0 | 19.36 | 9,083 |
| glm-5.4 | medium | 36 | 0 | 0 | 0 | 0.31 | 0 |
| MiniMax/MiniMax-M4 | medium | 36 | 48 | 1 | 1 | 21.39 | 34,871 |
| RedAtlas1.2-27B-Instruct | medium | 36 | 0 | 0 | 0 | 0.09 | 0 |

Actions include three invalid outputs. The agents made 83 map requests, nine proposal requests and one submission. Time includes tool work and grading. Fast transport failures skew averages. No speed or spend comparison follows from these numbers.

Session 120 was MiniMax hybrid, direct input, H1, repeat 2. It inspected the maps, emitted an invalid action, requested a solver suggestion and submitted that suggestion unchanged. The resulting 3.93 mm, one-bend trace had zero unsupported length. The naive baseline found the identical route. The same model's third repeat spent all four actions without submitting.

## Paired evidence

| Condition | Board | Direct pass@1 / pass@3 / pass^3 | MCP pass@1 / pass@3 / pass^3 | MCP minus direct, pass@1 |
| --- | --- | --- | --- | ---: |
| MiniMax hybrid | H1 | 1/3 · 1 · 0 | 0 · 0 · 0 | −1/3 |
| MiniMax hybrid | H2 | 0 · 0 · 0 | 0 · 0 · 0 | 0 |
| MiniMax hybrid | Both held-out projects, macro mean | 1/6 · 1/2 · 0 | 0 · 0 · 0 | −1/6 |
| Other model/arm pairs | Each held-out project | 0 · 0 · 0 | 0 · 0 · 0 | 0 |
| All model/arm pairs | E14 development | 0 · 0 · 0 | 0 · 0 · 0 | 0 |

Pass@1 is the observed fraction of sessions that eventually passed. Pass@3 and pass^3 are per-task indicators for at least one success and three successes, averaged by project. A failed task has zero successful repeats in that condition. Runtime errors remain in every denominator. Repeated sessions are not new boards. The [archive](summary.json) contains every paired group, with per-board deltas, counts, resource use and attempt outcomes. These rates describe end-to-end completion only.

| Board | Naive, both input modes | Solver, both input modes |
| --- | --- | --- |
| E14 | Gap 1.127748 mm, failed | Gap 0.890260 mm, passed |
| H1 | Gap 0 mm, passed | Gap 0 mm, passed |
| H2 | Base gate failed | Gap 0.480000 mm, failed |

The H2 witness passed with zero gap. This is the strongest remaining challenge in a tiny sample. [Standalone controls](controls.json) were also run independently from the full matrix.

## Provider accounting and limitations

* 36 GLM calls returned HTTP 400. During diagnostics, error text referred to effort. A local configuration entry is insufficient to establish which request options an endpoint accepts.
* 36 RedAtlas calls returned HTTP 502. The underlying cause is unknown.
* 106 sessions ended with HTTP 200 and no usable text block. The frozen adapter records these as runtime failures. The supplemental [transport log](transport.json) starts at session 23, after the first ten model sessions. Of 257 observed HTTP responses, 99 ended with `max_tokens`, 90 with `end_turn`, 34 with HTTP 400 and 34 with HTTP 502. Stop reasons for the first ten model sessions were not captured. The log is aggregate transport evidence in response order, without a per-session join key. A stop reason cannot be assigned retrospectively to each missing action.
* The 189 recorded HTTP 200 responses in that log reported 106,595 input and 216,344 output tokens. The main table omits responses without a usable text block and overlaps the supplemental log. **Do not sum the two sources.** Full billing is unknown.

The 1,900-token output cap is an important confound. For a new study, check model-specific option support, provider availability and output headroom on development data before freezing a new plan. Keep those diagnostics apart from a new, untouched holdout. Repeating this exact paid configuration is unlikely to provide useful evidence about routing ability.
