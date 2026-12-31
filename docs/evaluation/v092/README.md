# 20k response study · v0.9.2

**All four models submitted passing routes. All four later stopped on H2.** The [previous serial run](../core4/README.md) stopped on the first two DeepSeek responses at 6,000 tokens. In this study DeepSeek completed those two E14 sessions, with a peak of 19,523 reported output tokens in one response. A larger ceiling, a longer timeout and independent model queues changed together. These observations cannot isolate the effect of any one change.

[Protocol and paid commands](PROTOCOL.md) · [Archive with plan and tool traces](summary.json) · [Schema](../../../src/copperloop/evaluation/isolated.schema.json) · [Board provenance](../README.md)

## What actually ran

All four models passed the E14 tool check in eight calls. RedAtlas was excluded. The study scheduled 12 deterministic controls and 144 live sessions across three projects, two arms (standalone agent and solver-assisted hybrid), two inputs (direct maps and MCP inspection) and three repeats. The host ran all controls and **36 live sessions**. It retained the 10 runtime errors and left **108 live sessions unrun**. There was no global stop or paid retry.

| Model | Observed / planned | Passed | Runtime errors | Unrun | Mean session (s) |
| --- | ---: | ---: | ---: | ---: | ---: |
| DeepSeek Flash | 6 / 36 | 4 | 2 | 30 | 63.6 |
| Qwen4 Max | 6 / 36 | 4 | 2 | 30 | 97.7 |
| GLM-5.4 | 6 / 36 | 4 | 2 | 30 | 211.4 |
| MiniMax M4 | 18 / 36 | 14 | 4 | 18 | 126.2 |

Every model reached the first six standalone sessions. DeepSeek, Qwen and GLM each stopped after both H2 sessions in repeat one. MiniMax completed the first repeat, including the hybrid arm, then stopped after two consecutive H2 errors in the standalone arm of repeat two. All ten errors were HTTP 200 responses with `stop_reason=max_tokens`, 20,000 output tokens and no text action. None had submitted a route. All 26 model sessions that submitted a route passed on the first submission.

The rows above describe **unequal exposure**. No model completed three repeats of a condition. The archive excludes all 36 model sessions from formal pass@1, pass@3, pass^3 and paired model estimates. The only complete statistics are for the deterministic controls. Comparing 14/18 against 4/6 would confound the model with the tasks and arms it reached.

## Where the difference appeared

| Board | Split at freeze | Naive / solver passes | Standalone agent passes | Hybrid passes |
| --- | --- | --- | --- | --- |
| E14 · thermostat | Development | 0/2 · 2/2 | 10/10 | 2/2 |
| H1 · clock | Held out | 2/2 · 2/2 | 10/10 | 2/2 |
| H2 · vibration monitor | Held out, engineered opening | 0/2 · 0/2 | 1/10 | 1/2 |

Only MiniMax reached hybrid sessions. In the matched first standalone repeat, the four models passed 8/8 sessions on E14, 8/8 on H1 and 1/8 on H2. Direct input supplies maps up front and still allows another inspection. The experiment does not establish a causal benefit for either input mode.

**Two H2 passes, one distinct repair.** In session 35 MiniMax inspected the maps through MCP and submitted a route. In session 59 it received maps up front, inspected again, requested the solver's one-corner suggestion and submitted a different route. Both submissions used the same four bends. The solver passed DRC but left 0.48 mm unsupported against a 0.10 mm limit. The saved model trace measured 11.512679 mm with zero unsupported length outside pads. The naive route failed DRC. These are geometric checks on one public project with an engineered opening. They cannot establish signal integrity, EMI performance or generalization to new projects.

## Token accounting

The provider set the reasoning effort. The client sent `max_tokens=20000` per response and used a 360-second request timeout. It checks the 24,000 reported input-plus-output threshold **before** a new action. A final action can take a session above it, as in session 59 (29,388). No private reasoning or raw response bodies are archived.

| Formal traffic | Responses | Reported input | Reported output | Responses at cap |
| --- | ---: | ---: | ---: | ---: |
| DeepSeek Flash | 12 | 13,120 | 74,681 | 2 |
| Qwen4 Max | 9 | 18,073 | 63,429 | 2 |
| GLM-5.4 | 10 | 15,993 | 93,225 | 2 |
| MiniMax M4 | 44 | 38,831 | 249,846 | 4 |
| **Total** | **75** | **86,017** | **481,181** | **10** |

Of 26 passing model sessions, 16 included at least one response over 6,000 output tokens. Parsed actions account for 62,516 input and 281,181 output tokens. Another 23,501 input and 200,000 output tokens belong to the ten truncated responses. The separate preflight consumed 1,279 input and 343 output tokens. Counts are provider telemetry, without an independent billing or reasoning-token breakdown.

## Reproduce without model access

```sh
uv run copperloop eval report docs/evaluation/v092/summary.json --out runs/20k-report.html
uv run copperloop eval fetch
uv run copperloop eval replay docs/evaluation/v092/summary.json --out runs/20k-replay.html
```

The first command validates coverage, recorded scores, tool replies and transport counts offline. Positive journal entries start a scheduled session and negative entries finish it. Rows are stored in schedule order with gaps for unrun sessions. The verifier reconstructs each model's breaker state, rejects unexplained gaps and suppresses incomplete comparisons. The archive is a consistency record and cannot authenticate a provider exchange.

The fetch command downloads the pinned projects. Native replay with KiCad 10.0.8 regenerated 21 distinct task and waypoint combinations from 38 submissions. Every recorded grade matched, including four projection failures and two DRC failures in the controls. The [execution code](https://github.com/Gainlos/copperloop/commit/a6e93aa1ebfd7300e7594e66e7026151084742f4) was committed before formal dispatch. The plan records the code and task digests.
