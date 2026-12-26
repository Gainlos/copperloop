# Placement memory across objectives · v0.5.7

Can an agent reuse a compact layout when the next brief asks for more
separation? On **P13**, DeepSeek selected H11 from P12 and passed in one
attempt. On **P12**, it spent all three attempts on a weak starting point.
Across the four tasks, the agent passed **3/4** with an empty pool and **2/4**
with the full set of feasible candidates.

[Paired results](transfer.json) · [Replay archive](summary.json) ·
[Measured trade-offs](tradeoffs.json) · [Scoring and budgets](../tradeoffs/README.md)

![The P13 review showing H11, its two scores and the seven routed nets](review.png)

## Reproduce

From the repository root with Python 3.11+, uv and KiCad CLI 10, run

```sh
uv sync --locked
uv run copperloop bench fetch
uv run copperloop place transfer --history docs/tradeoffs/summary.json --case P13
uv run copperloop place replay docs/transfer/summary.json
```

After the board is cached, both placement commands work offline. The first
runs two rule policies. Omit `--case P13` for all four tasks. Replay uses the
snapshot of historical poses embedded in [summary.json](summary.json). It
rebuilds the candidate lists, executes the recorded choices, measures the boards
and checks the controls, admissions, attempts, retained rounds and scores.
It excludes model usage and elapsed time. It regenerates the HTML, paired
results and trade-off tables. It makes no model requests.

A **paid** run of all five policies uses

```sh
uv run copperloop place transfer --history docs/tradeoffs/summary.json --live --dsh
```

Use `--mode agent_cold`, `--mode agent_memory` or `--mode agent_screened`
to run a single model condition. Omit `--dsh` to use `DEEPSEEK_API_KEY`.

## How the pool works

1. **Pair the briefs.** P10 and P11 move eight components. P12 and P13 move
   ten. Within a pair only the brief and weights change. The [importer](../../src/copperloop/placement/transfer.py)
   checks the pinned board, case IDs and matching hard constraints. It takes
   submitted poses and provenance from the opposite task in a completed
   [v0.5.6 run](../tradeoffs/summary.json). The original and displaced controls
   are excluded. For a v0.5.7 source, only `rule_cold` and `agent_cold` can
   supply candidates. This prevents a warm run from feeding its own answer
   back through the other task. Provenance labels come from the supplied file.
2. **Measure again.** The [host](../../src/copperloop/placement/memory.py)
   assigns H IDs in import order, collapses identical sets of reference,
   position and rotation, and checks each unique placement on a new board
   copy. Legal placements undergo trial routing. The host keeps candidates
   that meet all hard limits, including those below the quality threshold.
   It recalculates both scores from area, separation, wire length and crowded
   length. Higher current scores rank first. Ties favor non-dominated layouts,
   then the smaller ID.
3. **Choose a starting point.** Each trial gets a private pool. The
   [planner](../../src/copperloop/placement/transfer_agent.py) calls
   `inspect_placement`, then `rank_candidates`. It sees IDs, provenance, raw
   metrics, scores and status. The host keeps the poses. Each
   `choose_placement` call can start a global search, reuse an ID or refine
   any visible candidate in a local neighborhood with fixed rotations.
   A new feasible pose receives a T ID. The planner can return to an earlier
   round even after a worse attempt. A pose can only be submitted once.
4. **Grade every submission.** Reuse costs one of three attempts and triggers
   fresh placement checks, routing and KiCad DRC on the target. Any hard
   failure scores zero. A score of **75** passes and stops the trial. The
   highest scoring feasible submission counts, with the earliest winning ties.
   The initial pool alone earns no credit.

## Measured results

KiCad 10.0.8 and DeepSeek Flash on one [STM32F4 REV2 board](https://github.com/pms67/STM32F4-Reference-PCB/tree/e0d1d8de53d43a6b82d834afdee54867cc44e89b)
under the [upstream MIT license](UPSTREAM-LICENSE).
The 20 runs used **31 target submissions**, 8 controls and 44 distinct prior
placements. The host admitted 20 prior placements. The rules reuse a passing
top candidate, refine a near miss within five points of passing, and otherwise
start a fresh search. Model conditions share instructions and limits of
seven requests, six tool calls and 30,000 tokens per trial.

| Policy | Passed | First try | Attempts | Mean score | Model tokens |
|---|---:|---:|---:|---:|---:|
| Rules, empty | 4/4 | 2/4 | 6 | 78.510 | — |
| Rules, full | 4/4 | 3/4 | 5 | 78.160 | — |
| DeepSeek, empty | 3/4 | 3/4 | 6 | 74.498 | 39,020 |
| DeepSeek, full | 2/4 | 1/4 | 9 | 71.980 | 62,641 |
| DeepSeek, screened | 4/4 | 3/4 | 5 | 81.019 | 37,585 |

| Task | Source | Admitted / tried | Best prior on target | Agent empty | Agent full | Agent screened |
|---|---|---:|---:|---:|---:|---:|
| P10 compact | P11 | 4/11 | 71.163 | 79.164 | 76.297 | 78.708 |
| P11 separation | P10 | 5/10 | 59.130 | 76.051 | 71.204 | 88.834 |
| P12 compact | P13 | 5/12 | 60.099 | 76.915 | 63.251 | 79.365 |
| P13 separation | P12 | 6/11 | 77.170 | 65.863 | 77.170 | 77.170 |

**Screening was exploratory.** After inspecting the first 16 trials we added
four runs with a minimum rescored value of 70 for historical candidates.
One candidate each survived on P10 and P13. P11 and P12 had exactly the
same initial observations and empty candidate lists as their cold runs,
yet their scores changed. Each cell contains a single trial. These data
cannot separate screening effects from model variability.

Rebuilding history took 47.90 seconds across the four tasks in the first
batch and another 47.14 seconds in the screened batch. Preparation is
reported separately from the target submissions. Fewer attempts alone
do not establish a wall-clock saving. The trial covers selected nets on
one board. It does not establish full-board routability or electrical performance.

## Inspect a decision

Open the printed HTML file. Switch between history conditions beside the
score. Select an ID in the candidate table to overlay its courtyards on the
board. Purple dashes show earlier poses for parts that moved or rotated.

- [P13 direct reuse](P13-agent_memory.json) carried H11 from 79.365 under
  the compact rubric to 77.170 for separation. The [screened run](P13-agent_screened.json)
  chose the same candidate. The cold agent reached only 65.863 in three rounds.
- [P10 rule refinement](P10-rule_memory.json) raised H05 from 71.163 to 78.708.
- [P11 full history](P11-agent_memory.json) returned to T01 twice. The first
  attempt remained best at 71.204. Here and in [P11 screened](P11-agent_screened.json)
  the model corrected one invalid tool request before measurement. Each trace
  preserves the rejected arguments. Neither request used a placement attempt.
- [P12 full history](P12-agent_memory.json) started at 60.099. The second
  round reached 63.251 and the third failed the routing budget. The second
  round counted.
