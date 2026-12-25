# Joint placement · v0.5.5

**How early should the solver place a part with little room to move?** In P9
the ferrite bead FB1 has to reach both the fuse and the input capacitor.
Placing it last produced a connected but overlong fuse trace in all three
fixed-order candidates. An offline rule and a DeepSeek agent both moved it to
the front of the search after the first failed measurement.

[20 measured results](summary.json) · [P9 agent calls](hybrid-tools.json) ·
[P9 rule calls](adaptive-tools.json) · [Work orders](../../src/copperloop/placement/dataset.py)

![P9 after replanning, showing the seven trial routes and the placement order](review.png)

## Reproduce

Use Python 3.11+, uv and KiCad CLI 10 from the repository root.

```sh
uv sync --locked
uv run copperloop bench fetch
uv run copperloop place replay docs/joint/summary.json
uv run copperloop place verify --case P6 --case P7 --case P8 --case P9
uv run copperloop place run --case P9 --mode adaptive
```

After caching the pinned input, these placement checks run offline. Replay solves
again from each cooperative goal and previous placement, or reapplies the submitted
coordinates for the other policies. It regenerates the controls, board files, DRC,
traces and scores. Timing and model usage are excluded from matching. The
v0.5.3 and v0.5.4 placement archives remain replayable.

Open the printed HTML file. Select P9, **Agent + 求解器** and **Net-(F1-Pad1)**.
Switch between rounds 1 and 2. The highlighted trace moves up to the fuse.
The table shows each net's length once. Select **BUCK_IN** to inspect three
separate pad pairs, or **全部网络** to see the other routes again.

To repeat the **paid** comparison, run

```sh
uv run copperloop place run --case P6 --case P7 --case P8 --case P9 --live --dsh
```

This includes both model policies. Use `--mode hybrid` for the agent and solver
alone. Omit `--dsh` to use `DEEPSEEK_API_KEY`. Without `--live`, the default
policies are pack, search and adaptive.

## Increasing the size of a local problem

The input is the [STM32F4 REV2 board](https://github.com/pms67/STM32F4-Reference-PCB/blob/e0d1d8de53d43a6b82d834afdee54867cc44e89b/STM32F4_REV2.kicad_pcb)
under the [upstream MIT license](UPSTREAM-LICENSE). U1 stays fixed. Each task
uses the [same board preparation and placement checks](../placement/README.md).
All four displaced starts pass geometry checks and fail the work order. All four
original placements pass when routed from scratch.

| Task | Movable parts | Pad pairs | Nets | Opens after reference probe | Reference trial length |
|---|---|---:|---:|---:|---:|
| P6 · Bootstrap and switch node | C4, L1, D2 | 4 | 2 | 109 | 12.646 mm |
| P7 · Enable and feedback | R1–R5 | 6 | 4 | 105 | 19.113 mm |
| P8 · Both groups in one window | P6 + P7, 8 parts | 10 | 6 | 101 | 31.357 mm |
| P9 · Add the input filter | P8 + C1, FB1, 10 parts | 13 | 7 | 100 | 34.616 mm |

The [grader](../../src/copperloop/placement/grade.py) checks the distance
between the two pad centers in every listed pair. Each distinct net then gets
one A* trial with a single length budget for its whole tree. For example,
BUCK_SW has three distance tests and four terminals. Its branches share a
13.5 mm budget. All terminals participate, including fixed pins outside a
listed pair. In P7 and P8 the input net includes fixed C1 and FB1.

Net order follows first occurrence in the work order. The first pair on a net
sets the terminal order, with the target first, other terminals sorted by name
and the source last. Earlier nets block later ones. The router uses F.Cu with
0.2 mm grid, width and clearance. For each connected tree of N pads, KiCad's
113 initial opens must fall by N − 1. Connectivity, clearances, DRC, dangling
tracks and lengths are checked on the saved probe.

A failed hard check scores zero. A pass earns 60 points plus up to 20 each for
the total pad distance and total trial length. Each term uses the ratio of
reference to measured value, capped at one. Only the last submission counts.

## What the planner controls

The [solver](../../src/copperloop/placement/joint.py) sees the public observation.
It precomputes legal grid positions against fixed obstacles, then rejects collisions
with already placed parts for each partial layout. It keeps up to 48 layouts per
step, ranking excess over span targets before its distance objective. Global
search uses 0.25 mm steps and four orientations. Refinement keeps the previous
angles and searches within ±0.25 mm per axis at 0.025 mm steps.

The [controller](../../src/copperloop/placement/controller.py) exposes
`inspect_placement` and either `place_components` or `solve_group`. Each policy
gets at most three submissions. For cooperative policies the solver chooses all
poses. In addition to [objectives and tighter preferences](../cooperation/README.md),
the planner can name distinct movable parts to try first. The solver delays a part
until a linked pad has a position. In P7 the agent prioritized R1, R3 and R5, but
R5 had to wait for R4. Placement order cannot change routing order or budgets.

The rule starts with shortest total span. On failure it prioritizes movable
endpoints of failed pairs in descending order of excess, then parts on failed
nets. If the requested priorities repeat, it refines locally. The agent receives
the same measurements and guidance to consider moving affected parts earlier.

## Measured comparison

One run per combination with KiCad 10.0.8 and DeepSeek Flash. All 20 executions
completed. The 32 submissions below exclude the eight control placements.

| Policy | Legal final layouts | First try | Passed | Submissions | Mean score |
|---|---:|---:|---:|---:|---:|
| Largest parts first, near window center | 4/4 | 0/4 | 0/4 | 4 | 0 |
| Fixed-order pin-distance search | 4/4 | 3/4 | 3/4 | 6 | 75 |
| Rules and solver | 4/4 | 3/4 | 4/4 | 5 | 100 |
| Direct DeepSeek coordinates | 0/4 | 0/4 | 0/4 | 12 | 0 |
| DeepSeek and solver | 4/4 | 3/4 | 4/4 | 5 | 99.283 |

All twelve direct coordinate proposals had courtyard overlaps. Fixed search
submitted its three best P9 candidates with FB1 last. Each had a 12.360 mm
fuse trace against a 3.8 mm budget.

| P9 | Search preference | First parts | FB1 to F1 | All seven nets | Score |
|---|---|---|---:|---:|---:|
| Rule, round 1 | shortest | C4, L1, D2 | 12.360 mm | 38.623 mm | 0 |
| Rule, round 2 | shortest | FB1, C1, C4 | 2.063 mm | 27.696 mm | 100 |
| Agent, round 1 | balanced | C4, L1, D2 | 13.094 mm | 38.850 mm | 0 |
| Agent, round 2 | shortest, 3.2 mm span target | FB1, C1, R1 | 2.063 mm | 27.696 mm | 100 |

The first agent proposal connected all nets but exceeded the distance limits from
FB1 to C1 and F1 as well as the fuse trace budget. The agent changed multiple
preferences on retry. The rule changed only priority. Both reached identical
P9 coordinates. On P7 the agent passed with 21.775 mm of copper against 17.989 mm
for the rule, accounting for its lower score.

These are overlapping tasks on one board. Limits are benchmark choices calibrated
against reference placements. The data establish neither a model advantage nor
cross-board generalization. Even a passing P9 has 100 remaining opens. The trial
does not assess full-board routing, supply current, return paths, thermal behavior
or electrical performance.
