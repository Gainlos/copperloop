# Adaptive placement retrieval · v0.5.9

When should the agent ask for a previous layout? In 64 new DeepSeek Flash
trials the adaptive policy passed **14/16**, compared with **6/16** for
full history. Empty history and fixed screening both passed **13/16**.
Fixed screening had the highest mean score. These four briefs share a board.

[Design](PROTOCOL.md) · [Execution order](protocol.json) · [Replay data](summary.json)
· [Paired statistics](statistics.json) · [Recovery exercise](#recovery-exercise)

![Retrieval decisions, paired changes and all 64 trial scores](review.png)

## Run the study

From the repository root with Python 3.11+ and uv, preview the schedule
and reproduce the report offline. Neither command needs KiCad or a model.

```sh
uv sync --locked
uv run copperloop place study --adaptive --history docs/tradeoffs/summary.json
uv run copperloop place analyze docs/adaptive/summary.json
```

Open the printed HTML. Select P10, then click a score in round 2 to see
a retrieved candidate that the agent left unused. Switch to P13 to see
direct reuse. The chart selector compares pass rates, scores, token counts
or submission counts for the same task and block.

With KiCad CLI 10 installed, cache the upstream project once and verify
both archives without model calls.

```sh
uv run copperloop bench fetch
uv run copperloop place replay docs/adaptive/summary.json
uv run python docs/adaptive/recovery.py
```

Replay rebuilds the library and candidate visibility at each step, reruns
the solver, probes the designated nets, runs DRC and compares poses, scores
and recovery events. Model requests, billing data and error labels are
historical observations. The board is [STM32F4 REV2](https://github.com/pms67/STM32F4-Reference-PCB/tree/e0d1d8de53d43a6b82d834afdee54867cc44e89b)
under the [upstream license](UPSTREAM-LICENSE).

For a **new paid batch**, use

```sh
uv run copperloop place study --adaptive --history docs/tradeoffs/summary.json --live --dsh
```

Omit `--dsh` to use `DEEPSEEK_API_KEY`. Use `--case P10` for one brief
and `--repeats` for multiples of four up to 28. Omitting `--adaptive`
preserves the [three-condition study](../study/README.md).

## What changes

The [host](../../src/copperloop/placement/adaptive.py) remeasures each
distinct pose from the opposite brief, then offers an anonymous summary
of the best untried feasible layout. The agent sees its target score,
distance to 75, score drop from the original objective and remaining
budget. The host withholds IDs and poses. The retrieval decision controls
access to model context. Preparing and measuring the library still costs
work in every condition.

- **Request or skip.** The model may call `retrieve_candidate` once, start
  globally, or defer the query. A prior scoring at least 75 can be reused
  or refined. A prior off the pace of an existing submission is unavailable.
- **Limit speculative refinement.** A below-target pose can only be refined.
  Add 20% of any objective-induced score drop to its distance from 75.
  Allow three points per remaining submission after setting one aside for
  recovery. Recheck after each attempt. P10's H05 costs 3.837 + 1.7366
  points against an initial allowance of 6. After one fresh miss the
  allowance falls to 3. The coefficients are heuristics.
- **Stop a failed branch.** If an attempt starting from history fails, keep
  its grade but retire its ID and any new child. With budget left the
  [MCP controller](../../src/copperloop/placement/transfer_agent.py) exposes
  only `restart_search` for the next submission. The agent picks global
  search parameters. Every proposal costs one of the same three attempts.

The [protocol commit](https://github.com/Gainlos/copperloop/commit/b64c1ae1a6198f0fff1074e191043a816cd783c2)
preceded collection. Each task ran four blocks. Each policy occupied each
position once and followed each other policy once. All trials used fresh
chats and pools. The three controls retained their previous prompts.
The adaptive condition changes instructions, tool availability and history
access together. Any difference reflects the combined policy.

## Results

KiCad CLI 10.0.8 verified 114 measured submissions. Reported input and output
totaled 770,707 tokens across all 64 agent trials. A [P13 empty trial](P13-R01-cold.json)
hit the model request limit after three zero-score placements. It counts
as a failure at zero, with no rerun. The CLI exits with status 2 for a
batch containing an execution error and still saves the evidence.

| Policy | Passed | Mean score | Submissions | Tokens |
|---|---:|---:|---:|---:|
| Empty | 13/16 | 74.097 | 27 | 179,806 |
| Full | 6/16 | 69.834 | 37 | 255,102 |
| Fixed ≥70 | 13/16 | 79.041 | 27 | 170,691 |
| Adaptive | 14/16 | 76.725 | 23 | 165,108 |

| Task | Empty | Full | Fixed | Adaptive | Priors fetched / used |
|---|---:|---:|---:|---:|---:|
| P10 · 8 compact | 4 | 2 | 1 | 3 | 4 / 2 |
| P11 · 8 separation | 4 | 0 | 4 | 4 | 0 / 0 |
| P12 · 10 compact | 4 | 0 | 4 | 3 | 0 / 0 |
| P13 · 10 separation | 1 | 4 | 4 | 4 | 4 / 4 |

| Baseline → adaptive | Fail to pass | Pass to fail | Pass rate change in percentage points, 95% interval |
|---|---:|---:|---:|
| Full | 8 | 0 | +50.00 [+37.50, +62.50] |
| Empty | 3 | 2 | +6.25 [−12.50, +25.00] |
| Fixed ≥70 | 3 | 2 | +6.25 [−18.75, +25.00] |

The [analysis](../../src/copperloop/placement/study_stats.py) resamples
complete blocks within each task 10,000 times with seed 58. Intervals
are descriptive percentile intervals on the same four briefs. The
adaptive policy used 35.3% fewer tokens than full history. Its small pass
advantage over fixed screening and empty history remains uncertain.

## Inspect the decisions

- **P10** · The agent [refined H05](P10-R01-adaptive.json) to 78.475.
  In [round 2](P10-R02-adaptive.json), [round 3](P10-R03-adaptive.json)
  and [round 4](P10-R04-adaptive.json), it tried copying H05 at 71.163.
  The host rejected each request before measurement. The agent switched
  to global search twice and refinement once. Unaccepted requests are
  visible in the traces without a corresponding successful tool result.
- **P11 and P12** · Neither prior met the initial budget. The agent
  [searched globally on P11](P11-R02-adaptive.json). On P12 compare the
  [full](P12-R02-memory.json) and [adaptive](P12-R02-adaptive.json)
  trajectories. [Round 1](P12-R01-adaptive.json) also shows that a
  fresh search can still fail.
- **P13** · All four runs [reused H11](P13-R01-adaptive.json) at 77.170.

The adaptive and fixed rules initially admitted the same candidates on
these tasks. No query was deferred. The six measured transfers all passed,
so there were **zero natural restarts**. These data do not isolate the
benefit of the budget formula or estimate a natural recovery rate.

## Recovery exercise

Separately, [a deterministic test](../../tests/test_adaptive.py) exercises
the MCP path with fixed choices. After observing no natural restarts we
also ran [four model continuations](recovery.json). The [script](recovery.py)
replays inspection, retrieval and the first refinement from v0.5.8 P10
round 1 with full history. KiCad remeasures the miss at 73.816. H05 and
T01 become unavailable. The host requires global search and DeepSeek
chooses its parameters. The next scores were [79.084](recovery-R01.json),
[79.164](recovery-R02.json), [79.164](recovery-R03.json) and
[79.084](recovery-R04.json). The first three planner turns in each trace
are scripted. All four continuations share one starting point and are
excluded from the study. Append `--live --dsh` to the recovery command
only to pay for a new set of continuations.
