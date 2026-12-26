# When does placement memory help? · v0.5.8

Across 72 new DeepSeek Flash trials, the agent passed **22/24** with an empty
pool, **13/24** with full history and **21/24** with screened history. All 11
pass-to-fail changes with full history occurred on P11 and P12. The best
prior on either task scored at most 60.099 against a target of 75.

[Study design](PROTOCOL.md) · [Frozen order](protocol.json) ·
[All trials](summary.json) · [Statistics by group and brief](statistics.json)

![Three policies per round, paired changes and retained proposals for P12](review.png)

## Reproduce

From the repository root, with uv and Python 3.11 or newer, run

```sh
uv sync --locked
uv run copperloop place study --history docs/tradeoffs/summary.json
uv run copperloop place analyze docs/study/summary.json
```

The first placement command previews the schedule. The second checks the
block structure, candidate eligibility, saved measurements, scores and
retained rounds, then writes `statistics.json` and a standalone `index.html`.
Both work without KiCad or model credentials. Select a task group or metric.
Click a score to see the three runs from the same block, including execution
order, candidate IDs and individual submissions.

For **physical replay**, install KiCad CLI 10 and run

```sh
uv run copperloop bench fetch
uv run copperloop place replay docs/study/summary.json
```

Replay rebuilds controls and history, runs the recorded searches and checks
the resulting layouts with routing probes and KiCad DRC. It compares all
72 trials with their recorded decisions, poses, hard checks, raw measurements
and scores. Model calls, error labels, token counts and latency are historical
observations. Replay does not recreate them. The two offline commands serve
different purposes. Use replay to check the physical evidence independently.

To collect a **new paid batch**, add explicit model access

```sh
uv run copperloop place study --history docs/tradeoffs/summary.json --live --dsh
```

Omit `--dsh` to use `DEEPSEEK_API_KEY`. Repeat `--case` to select tasks.
Choose 6, 12, 18, 24 or 30 blocks per task with `--repeats`. Six blocks on
all four tasks mean 72 agent trials and up to 216 measured placements.
Each trial can make multiple model requests. The host saves a raw tool
trace, full result, compact trial record and KiCad artifacts in each trial
folder before finishing the study.

## Experiment

The [order and analysis plan](https://github.com/Gainlos/copperloop/commit/e5616572cca1c36c11f63d49c0f59d6458f245cd) were committed
locally before this batch. The threshold came from [v0.5.7](../transfer/README.md).
The pilot results do not enter these estimates. All three conditions use
the same prompt, tools, solver, verification rules and three-attempt budget.
Each task has its own worker. Each block executes the three conditions in
sequence. All six permutations appear once per task. Each trial starts
with a new chat and a private pool. There is no common model seed across calls.

The [host](../../src/copperloop/placement/study.py) rebuilds 44 previous proposals
from the opposite objectives on the pinned [STM32F4 REV2 board](https://github.com/pms67/STM32F4-Reference-PCB/tree/e0d1d8de53d43a6b82d834afdee54867cc44e89b)
under the [upstream license](UPSTREAM-LICENSE). KiCad 10.0.8 and the
[original grading rules](../tradeoffs/README.md) admit 20 feasible poses.
The screened pool retains only historical poses scoring at least 70 on
the target. All three policies can refine their own new candidates.

| Condition | Passed | Mean score | Within-task variance | Submissions | Tokens |
|---|---:|---:|---:|---:|---:|
| Empty | 22/24 | 79.022 | 24.957 | 39 | 246,764 |
| Full | 13/24 | 71.362 | 23.530 | 55 | 368,870 |
| Screened | 21/24 | 77.594 | 9.472 | 41 | 254,711 |

All trials completed. The initial report step encountered a stale Python import
during development. A fresh process rebuilt the report from the saved trials.
No live trial was repeated. There were 135 measured submissions and 870,345
reported input and output tokens. Tool requests that led to no measurement
consume no placement attempt. Historical preparation is timed separately
per task. Reported token counts do not include earlier work to generate
the library. They do not measure monetary cost.

| Target | Feasible / kept | Best prior | Empty | Full | Screened |
|---|---:|---:|---:|---:|---:|
| P10 · 8 parts, compact | 4 / 1 | 71.163 | 6/6 | 6/6 | 5/6 |
| P11 · 8 parts, separation | 5 / 0 | 59.130 | 6/6 | 1/6 | 4/6 |
| P12 · 10 parts, compact | 5 / 0 | 60.099 | 6/6 | 0/6 | 6/6 |
| P13 · 10 parts, separation | 6 / 1 | 77.170 | 4/6 | 6/6 | 6/6 |

## Paired differences

Each row compares the second condition with the first for the same task
and block. A loss means a pass followed by a failure in that comparison,
regardless of execution order. The conditional loss rate divides losses
by the number of baseline passes. Unconditional rates and both-stable
counts are also available in [statistics.json](statistics.json).

| From → to | Gains | Losses | Losses / baseline passes | Pass rate change in pp, 95% interval | Mean score change | Tokens per trial change |
|---|---:|---:|---:|---:|---:|---:|
| Empty → full | 2 | 11 | 11/22 | −37.50 [−50.00, −25.00] | −7.660 | +5,088 |
| Empty → screened | 2 | 3 | 3/22 | −4.17 [−20.83, +12.50] | −1.428 | +331 |
| Full → screened | 10 | 2 | 2/13 | +33.33 [+16.67, +50.00] | +6.232 | −4,757 |

[Analysis code](../../src/copperloop/placement/study_stats.py) averages the
sample variances computed separately on each brief. It resamples complete
three-condition blocks with replacement within each task, preserving
the six blocks per task and equal task weights. Intervals use the 2.5th
and 97.5th percentiles of 10,000 draws with seed 58. With six observations
per task, intervals can collapse to a point. They describe variation on
these fixed briefs. They do not cover variation across boards, new tasks,
model upgrades or other scoring thresholds.

## Three blocks worth inspecting

- **P12, round 2.** The [full pool](P12-R02-memory.json) planner copied
  H05 at 60.099 and refined it twice, peaking at 65.877. Both
  [empty](P12-R02-cold.json) and [screened](P12-R02-screened.json) passed
  on the first global search. Across P11 and P12 the full planner started
  from history in 11 of 12 trials. All 11 failed.
- **P13, round 2.** The [empty pool](P13-R02-cold.json) reached 64.881.
  [Full](P13-R02-memory.json) refined H11 to 80.378 and
  [screened](P13-R02-screened.json) reused it at 77.170. All six screened
  runs chose H11 and scored identically. P13 accounts for much of the
  observed reduction in variance.
- **P11, round 6.** [Empty](P11-R06-cold.json) scored 83.314 and
  [screened](P11-R06-screened.json) scored 72.579 despite identical
  initial observations and empty rankings. [Full](P11-R06-memory.json)
  started from H03 and reached 63.734. This illustrates why a paired
  pass-to-fail change alone cannot identify a causal memory effect.

Screening used 30.9% fewer tokens than full history. Its interval against
empty history includes zero for pass rate and mean score. These observations
support testing selective retrieval on more boards before changing defaults.
