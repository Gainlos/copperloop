# Multi-objective placement · v0.5.6

Can a planner change its layout when priorities change? The rule policy selected
a different layout for each brief. On the ten-part board it spent 39.28 mm²
more area to increase the closest switch-to-feedback gap from 1.12 to 5.006 mm.
Both solutions pass every geometric and routing check. Swapping their scoring
weights reverses their ranking.

[All submissions](summary.json) · [Paired scores and Pareto frontiers](tradeoffs.json)
· [P12 DeepSeek calls](P12-hybrid.json) · [P13 rule calls](P13-adaptive.json)

![P13 clearance, routing, component bounds and measured trade-offs](review.png)

## Reproduce

From the project root with Python 3.11+, uv and KiCad CLI 10, run

```sh
uv sync --locked
uv run copperloop bench fetch
uv run copperloop place replay docs/tradeoffs/summary.json
uv run copperloop place run --case P12 --case P13 --mode adaptive
```

After fetching the pinned board, both experiments run offline. Replay rebuilds
cooperative placements from the goals, remeasures all board copies, compares
the controls, attempts, retained rounds and scores, then regenerates the HTML
and `tradeoffs.json`. Elapsed times and model usage are excluded from matching.

Open the printed HTML file. Select P12 or P13 and **规则 + 求解器**. White lines
outline the occupied box and show the closest pair of courtyards. The table shows
each proposal under both scoring profiles. Move the slider from **紧凑** to
**分区** to interpolate between the two scores. **查看布局** opens the measured
round with the highest interpolated score on the observed frontier. This
exploration leaves the official scores unchanged.

A new **paid** comparison uses

```sh
uv run copperloop place run --case P10 --case P11 --case P12 --case P13 --live --dsh
```

Use `--mode hybrid` to include only the model steering the solver. Omit
`--dsh` to use DEEPSEEK_API_KEY.

## Work orders

P10 and P11 share the eight-part [P8 fixture](../joint/README.md).
P12 and P13 share P9's ten parts. C1 and FB1 lead the default search order
on both ten-part tasks, including fixed search, following the earlier P9
experiment. Within a pair only the brief and scoring priorities change.
Both use the same source, displaced input, legal region, pad pairs, hard
budgets, router and probe order. The [upstream MIT license](UPSTREAM-LICENSE)
covers the pinned STM32F4 REV2 input.

The [host](../../src/copperloop/placement/grade.py) verifies preservation, full
courtyards, edge clearance, overlap, KiCad design rules, pad distances, complete
net connectivity and trial lengths on saved boards. Any hard failure scores
zero. A displaced control must be legal and fail the work order. The reference
must meet hard limits. Its quality score is measured like any other proposal.

| Measurement | Zero credit | Full credit | Compact P10/P12 | Separation P11/P13 |
|---|---:|---:|---:|---:|
| Axis-aligned bounding area of moving courtyards | 220 mm² | 145 mm² | 55 | 10 |
| Minimum gap between switch and feedback courtyards | 0 mm | 5 mm | 10 | 55 |
| Total trial wire | 40 mm | 25 mm | 25 | 10 |
| Crowded trial wire | 6 mm | 0 mm | 10 | 25 |

[Scoring](../../src/copperloop/placement/trade.py) clips each linear fraction
between zero and one, multiplies by its column weight and rounds the sum to
three decimals. A score of **75** passes. Each policy stops on success or after
up to three proposals. The best feasible round counts, with earliest winning
ties. Center packing has one proposal. Earlier tasks retain their original rules.

The switch group contains C4, L1 and D2. The feedback group contains R3, R4
and R5. Gap is the minimum Euclidean boundary distance between the two groups.
Crowding counts the length of each routed centerline within 1 mm of any other
net's centerline. The grader unions each net's segments and clips against one
buffer around the other nets. Each affected net contributes once per location.
This is a local routing-density proxy on the single trial layer.

The [solver](../../src/copperloop/placement/joint.py) ranks span excess first.
The new `solve_tradeoff` tool adds three coefficients from 0 to 5 to the existing
search interface. Compact penalizes bounding area divided by ten. Separate rewards
group clearance capped at 5 mm. Spread penalizes each shortfall below 2 mm
between listed pads of different nets. The last term estimates future crowding.
The host alone fixes the rubric and measures actual trial traces.

The rule begins with shortest total span and coefficient 1 on the dominant
objective. After a feasible miss it raises that coefficient to 3, then tries
local refinement if needed. Hard failures trigger global search prioritizing
implicated parts. A local search that exhausts its beam retries while reserving
each pending part's previous location. In these four tasks the planner has a
26,000-token limit, seven requests and six tool calls, including inspection.

## Results

KiCad 10.0.8 and DeepSeek Flash. The 20 completed runs contain 44 measured submissions. An extra P10 direct
request listed 11 parts and failed schema validation before measurement.
Legal counts placement checks only. Pass counts include the trial route checks
and the quality threshold.

| Policy | Legal | Passed | Submissions | Mean score |
|---|---:|---:|---:|---:|
| Center packing | 4/4 | 0/4 | 4 | 0 |
| Fixed distance search | 4/4 | 0/4 | 12 | 53.844 |
| Rules and solver | 4/4 | 4/4 | 6 | 78.510 |
| Direct model coordinates | 0/4 | 0/4 | 12 | 0 |
| DeepSeek and solver | 4/4 | 2/4 | 10 | 40.054 |

| Rule proposal | Area (mm²) | Gap (mm) | Compact score | Separation score |
|---|---:|---:|---:|---:|
| P10 | 150.998 | 0.790 | **76.526** | 32.529 |
| P11 | 177.663 | 4.040 | 71.163 | **79.846** |
| P12 | 152.805 | 1.120 | **76.915** | 49.620 |
| P13 | 192.085 | 5.006 | 52.002 | **80.751** |

The [P10 agent](P10-hybrid.json) scored 80.850 and the P12 agent scored
79.365. The P12 layout would also score 77.170 under separation weights.
Every independent P11 and P13 agent attempt broke at least one hard pad-distance
limit. Cross-scores are diagnostic only. No layout transfers between tasks.

A strict reversal requires both retained layouts to be feasible and each to
beat its counterpart under its own rubric. Missing or infeasible comparisons
are null. The observed frontier pools all hard-feasible submissions within
each pair, excluding controls, collapsing identical measurement vectors and
discarding dominated vectors before score clipping. There are four surviving
vectors out of six distinct ones for eight parts and five out of eight for ten.
Linear interpolation may skip some non-dominated alternatives.

### Interrupted runs and scope

Two initial P12 executions did not complete. The [direct model](initial-agent.json)
stopped after inspection. In the [solver trial](initial-hybrid.json) early moves
in local refinement left no position for D2. After adding the reservation fallback,
only those two executions were repeated once, with matching inputs and controls.
The aggregate includes the completed replacements. The interrupted rows and tool
traces remain separate for audit. The failed refinement is a regression fixture.

The scales, weights, group definitions and threshold are experimental choices
informed by pilot runs on this board. Each combination has one completed sample.
This measures local placement and selected trial nets. Whole-board congestion,
return paths, electrical isolation, manufacturing fitness and model generalization
remain untested.
