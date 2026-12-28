# DeepSeek decisions on routed PCBs

[中文](../../zh.md) · [Work orders and grading](../README.md) · [Decision log](summary.json) · [Statistics](statistics.json)

**Can an agent tell when a frozen trace actually blocks a move?** On E09, DeepSeek requested review for a frozen LED net. The independent checker found that the moved pad still touched the old copper. On its second attempt the model kept that net but tried to extend a non-collinear terminal on the other one. On its last attempt it kept the frozen trace, rerouted the other net and passed with **96.985 points**. The same review request was justified on E04 and E07 for their respective frozen nets.

![E09 decisions and measured copper after two failed attempts](report.png)

## Reproduce the experiment

Run from the repository root with Python 3.11+ and uv. The first command after installation rebuilds the interactive dashboard offline. Switch orders and attempts to see the exact decision, target pads, previous tracks, measured changes and failed checks.

```sh
uv sync --locked
uv run copperloop eco report docs/eco/agent/summary.json
```

Physical replay requires KiCad CLI 10 and cached projects. This archive used KiCad 10.0.8. Replay uses recorded actions, verifies new observations against the log and compares all reconstructed attempts including failed edits. Model outputs, latency and token usage are historical. Replay makes no model requests.

```sh
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/agent/summary.json
```

For a **new, billable run**, set `DEEPSEEK_API_KEY` in the environment or add `--dsh` to read the local dsh credential. Only the DeepSeek provider is supported. Omit the repeatable `--case` option to run all nine once. Use `--out PATH` to choose the parent of a new run directory.

```sh
uv run copperloop eco run --case E09 --model deepseek:deepseek-flash
uv run copperloop eco run --dsh
```

Each order starts with fresh messages, a new MCP process and a copy of the pinned board. The model receives the work-order prompt and measurements of the two nets. Only the host reads the pinned project, edits boards and runs the grader. The agent has no file, shell, baseline or reference-answer tool. This is an interface boundary, not an OS sandbox.

## Who chooses what

1. [inspect_eco](../../../src/copperloop/eco/server.py) returns the local window, limits, frozen net or locked segment, old segments and moved pad envelopes. The gap is the distance from the moved pad to same-net copper. Zero means contact. Geometry, locks and DRC are still checked.
2. The [model](../../../src/copperloop/eco/planner.py) calls `submit_eco` with one action per target net, or a named request for human review. It can combine actions and set routing order. There is no automatic switch to a reference policy.
3. The [host](../../../src/copperloop/eco/actions.py) applies the specified move. `keep` preserves a net's existing segments. `extend` lengthens a collinear terminal to the new pad center without shortening the original. `reroute` replaces that net's tracks with a local A* route. Keeps and extensions precede reroutes. Reroutes run in the submitted order. Model decisions concern repair policy, while the solver chooses the detailed path.
4. A review submits the untouched board with the claimed frozen net. The [independent grader](../../../src/copperloop/eco/verifier.py) checks whether moving the part would really disconnect that net. Physical changes use the same checks and score as v0.7.0.
5. An impossible edit consumes one submission at zero points without producing a board. Otherwise the grader reopens the submitted copy and runs KiCad. Feedback includes the issue or failed checks, disconnected nets, DRC errors, open connections, outside-fill area, score and remaining budget. A retry starts from the original. A pass ends submission access. There are at most three submissions per order.

The shared [Pydantic AI runner](../../../src/copperloop/competition/controller.py) limits each order to 7 requests, 6 tool calls, 18,000 total tokens and a 150 s async timeout. Model responses are capped at 900 tokens per request. Thinking is disabled for the default Flash model. Duplicate decisions and invalid net lists are rejected before physical submission. No-submission errors count as failures. Per-order timing includes the MCP process, model and grading, excluding initial board export. A live batch exits 1 on any failed order or recorded execution error, 0 on full success. Invalid input or setup errors exit 2.

## One live run

The 9 simulated work orders use 3 real routed boards. Some orders share geometry. All trials below are from **one pass through the suite**, including failures. The 5/9 first submissions and 8/9 final results describe that run. There was no separate no-feedback treatment or repeated sampling.

| Order | Submitted actions in sequence | Last score |
|---|---|---:|
| E01 | Extend both → reroute both → unjustified review | 0 |
| E02 | Reroute both | 85.827 |
| E03 | Extend anode, reroute cathode | 91.891 |
| E04 | Review frozen cathode | 100 |
| E05 | Extend both → reroute both | 94.711 |
| E06 | Keep both → extend both → reroute both | 94.558 |
| E07 | Review frozen MCU-side USB net | 100 |
| E08 | Reroute both | 95.020 |
| E09 | Unjustified review → keep and extend → keep and reroute | 96.985 |

- Six accepted board changes, two correct reviews and one failed order. Two of four review submissions were unjustified. The initial review on E09 was corrected.
- 16 submissions, including four rejected extension attempts and 12 boards graded by KiCad. The published mean of 84.332 includes decision scores for reviews. Network action counts include requests that failed before a board was produced.
- 34 model requests, 25 tool calls, 43,087 input tokens, 4,443 output tokens and 54.87 seconds summed across the nine agent sessions.
- On E01 the full reroute was connected and DRC clean, but changed 0.062509565 mm² outside a 0.001 mm² limit. The model then requested review despite there being no frozen net. The [scripted selective control](../summary.json) passed the same order using a mixed repair. That control passed all nine once, while the scripted reroute passed four. The agent had a larger submission budget, so these counts do not establish a general ranking.

The public archive contains observations, normalized decisions, issues, grades and usage. The offline audit checks accounting, pad gaps, action consistency and centerline measurements. Physical replay is required to recheck board identity, fills and DRC. A fresh run also writes a local tool trace for each order. No API credentials are required to inspect the archived experiment.
