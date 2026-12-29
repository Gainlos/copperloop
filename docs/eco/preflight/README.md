# Does mandatory geometry preflight improve ECO decisions?

DeepSeek Flash chose to check geometry **before its first submission in all 36 optional sessions**.
Requiring the check yielded two more first passes and one fewer final pass than offering it.
Both policies produced **34/36 passing sessions with a normal agent exit**. On this sample the
largest difference was between having the tool available and working directly from coordinates.

[中文说明](../../zh.md) · [108 sessions](summary.json) · [Statistics](statistics.json) ·
[Work orders](../orders/) · [MCP implementation](../../../src/copperloop/eco/preflight.py)

![Interactive dashboard showing three conditions, a per-order matrix and the E09 tool reply](report.png)

## Results

| Policy | First pass | Final pass | Pass with normal exit | Repairs + valid reviews | Mean tokens per session |
|---|---:|---:|---:|---:|---:|
| No tool | 13/36 | 31/36 | 31/36 | 23 + 8 | 5,489 |
| Optional | 30/36 | 35/36 | 34/36 | 27 + 8 | 6,451 |
| Required | 32/36 | 34/36 | 34/36 | 26 + 8 | 5,965 |

Each work order passes on an independently verified repair or a justified request for human
review with the original board intact. Sessions with no decision count as failures.
A grade stands if the model subsequently fails to finish. The normal-exit column additionally
requires a clean run. The token means include all requests in all sessions, including retries.

| Policy | Check before any submission / later / none | First submissions with conflicts | Conflicts across all submissions | Failed straight extensions | Rejected / all review requests |
|---|---:|---:|---:|---:|---:|
| No tool | 0 / 0 / 36 | 23/36 | 35/69 | 20 | 2/10 |
| Optional | 36 / 0 / 0 | 3/36 | 6/44 | 0 | 1/9 |
| Required | 36 / 0 / 0 | 3/35 | 4/39 | 0 | 0/8 |

The evaluator flags proposals that keep disconnected copper, extend a terminal in an impossible
direction, alter protected tracks or request review without a frozen-net disconnect. A submission
counts once even if it has multiple conflicts. The straight-extension column counts actual build
failures. No geometry check changes a submitted action or prevents a conflicting edit from reaching
the independent grader.

### What happened on E09?

On this order, both moved pads still touch their old tracks. The frozen net can stay.
Keeping **both** tracks fails the route geometry check. Retaining the frozen trace and
rerouting `/LED` passes with **96.985 points**.

- Optional, repeat 1. The agent first requested review and then rerouted the frozen net.
  Its third submission passed. The session reached the seven-request limit before the final response.
- Required, repeat 3. The agent inspected the board and checked geometry, then ended without
  a submission. This explains the 35 first submissions across 36 sessions.
- Required, repeat 4. The agent rerouted the frozen net twice in different routing orders,
  then kept both traces. All three proposals failed.

Across matched order and repetition slots, required beat optional on E01 repeat 2, lost on
E09 repeats 3 and 4, and tied in the other 33 slots. It used **486 fewer tokens per session**
on average. Each slot is a separate model sample. The policies share no random seed.
Several orders share the same underlying layout. With one model, three boards and universal
optional uptake, these results give little evidence for an additional benefit from enforcing
the call. The prompt wording and the submission gate change together.

## Protocol

The run used `deepseek:deepseek-flash`, KiCad 10.0.8 and three workers. Each of nine
[local ECOs](../README.md) ran four times per policy with fresh agent state. Launch order
rotates within each block. All three policies have the same detailed verifier feedback,
no ECO Skill, a limit of three submissions from the untouched original, seven model requests,
six completed tools, 18,000 total tokens and a 150-second session timeout.
The no-tool condition was run alongside the others. It uses the detailed feedback policy
from [v0.7.2](../study/README.md).

1. `inspect_eco` supplies the order, pad coordinates and bounds, gap, original tracks and constraints.
2. In the optional arm, the agent **may** call `check_eco_geometry` once before submission or
   after a failed proposal while it still has attempts left. In the required arm, the agent
   **must** call it. The host hides and blocks `submit_eco` until the checked result is returned.
   This uses one tool call and zero submission slots.
3. The tool measures contact between a rectangular pad envelope and the union of same-net
   tracks buffered by half their width. A forward extension must start at the old terminal and
   follow its ray. The test uses integer nanometres, a zero cross product and a positive dot
   product. The tool identifies locked segments and frozen networks. Its input is the same
   public observation the agent sees. No routing, refill, DRC or reference solution is involved.
4. The agent selects edits or human review. The host applies the edits, routes requested nets
   in order and grades every buildable proposal. The report reconstructs each tool response
   from the archived inputs and distinguishes checks before the first submission, late checks
   and skipped checks.

## Reproduce

From the repository root with Python 3.11+ and uv, rebuild the dashboard without a key,
KiCad or board downloads. Open the printed HTML path and select any order, policy and repeat.

```sh
uv sync --locked
uv run copperloop eco report docs/eco/preflight/summary.json
```

For a physical replay, install KiCad CLI 10.0.8 and fetch the pinned projects once.
The replay remeasured **50 unique order and ordered-decision pairs** and matched all **152
submissions**, including 22 proposals that could not build. It regenerated identical summary
and statistics files without a model call.

```sh
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/preflight/summary.json
```

The following command starts **108 new billable sessions** using local dsh credentials.
Alternatively set `DEEPSEEK_API_KEY` and omit `--dsh`. Add `--case E09` for a single order.
The experiment records every session, even if it ends with a model error. The live command
returns status 1 after writing the report if any session has an error. The published run
includes the two E09 exceptions above.

```sh
uv run copperloop eco preflight --repeats 4 --jobs 3 --dsh
```
