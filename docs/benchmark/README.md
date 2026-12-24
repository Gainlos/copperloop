# Ground pour benchmark · v1

**18 tasks, 7 layouts and 63 allowed task–plan combinations.** Fifteen tasks have
a feasible answer. Three are negative controls. All boards are synthetic variations
of the same two-connector circuit. This is a small regression suite for tool use
and verification. It does not estimate performance across production PCB projects.

[Real board suite](../real/README.md) · [中文说明](../zh.md#v03-评测集) · [Case definitions](../../src/copperloop/benchmark/cases.json) ·
[Measured reference](verification.json) · [Scoring code](../../src/copperloop/scoring.py)

## Reproduce

Use Python 3.11+, uv and KiCad CLI 10.x. Run from the repository root.

```sh
uv sync --locked
uv run copperloop bench list
uv run copperloop bench verify
uv run copperloop bench run --strategy fixed
uv run copperloop bench run --strategy density
```

The first command installs dependencies. Listing cases needs no KiCad installation.
Verification and both baselines run offline. Each invocation gets its own workspace.
Open the printed `index.html` for a batch and follow the case links to individual board
plots and traces. `summary.json` is updated after each case.

To run the two ambiguous boards with a model, set `DEEPSEEK_API_KEY` or add `--dsh`
to use dsh's saved DeepSeek key. **Model calls can incur charges.** Omitting the
case filters selects all 18 tasks. Benchmark runs pre-approve edits only on generated
copies and never accept arbitrary board paths.

```sh
uv run copperloop bench run --strategy single --case cl-17 --case cl-18
uv run copperloop bench run --strategy feedback --case cl-17 --case cl-18
```

## What the agent sees

[The fixture builder](../../src/copperloop/benchmark/dataset.py) moves whole nets
between layers, adjusts trace width and changes the board margins. The agent gets
a natural-language request, allowed parameters, scoring weights, budget and MCP
observations. These include an estimate of non-ground track area per side, computed
as the sum of straight segment length times width. Overlaps and clearance effects
make this an imperfect predictor of actual fill.

The host retains the case ID, layout name, category, reference measurements and
solution indices. These fields are excluded from the prompt and tool responses.
The case file is public, so this is an open development set.

| Cases | Purpose |
| --- | --- |
| cl-01 to cl-03 | Fixed inputs check the tool protocol and artifact verifier. |
| cl-04, cl-05, cl-07, cl-08 | Two permitted plans require a layer or clearance choice. |
| cl-09 to cl-11, cl-13 to cl-15 | Four or six plans compete for two or three tries. Two tasks reward a preferred layer. |
| cl-17 and cl-18 | Identical observations, different feasible sides. Tests recovery from a poor first choice. |
| cl-06, cl-12, cl-16 | No allowed plan reaches the target. Even a clean DRC is insufficient. |

### An ambiguous pair

Both boards expose **38.00 mm²** of estimated signal routing per side. Their prompts,
tool observations, target (91%), clearances and trial budgets match. The distribution
of routes differs. Exactly one of the six plans works on each board.

| Case | F.Cu at 0.2 mm | B.Cu at 0.2 mm | Required fill |
| --- | ---: | ---: | ---: |
| cl-17 | **91.73%** | 90.47% | 91% |
| cl-18 | 90.47% | **91.73%** | 91% |

Both 0.3 mm and 0.45 mm fail on both sides. The measured feedback lets the planner
distinguish the boards after an edit.

## Grading contract

`bench verify` enumerates every plan, ignoring the agent's search budget. A new
candidate starts from the clean normalized input each time. KiCad refills it and runs
DRC. The verifier unions filled polygons, intersects them with the requested rectangle
and compares the unrounded fraction to the target. It also checks the zone and routing.
The reference label `solution_indices` uses one-based indices in clearance-major order,
then layer order as listed. Verification checks the exact set of passing indices and
requires physically valid candidates, including unsuccessful ones.

- **Validity gate.** A missing or extra zone, incorrect net, layer, boundary or clearance,
  changed tracks, arcs or vias, a DRC error or an unconnected item means failure and zero
  points. A no-op also scores zero. The host rejects unapproved and duplicate plans.
- **Completion gate.** A valid board passes only if it meets the minimum coverage.
  The final measured attempt decides the outcome. An earlier higher score cannot replace it.
- **Points.** The default rubric awards up to 50 points for progress, proportional to
  `min(actual fill / target fill, 1)`, and 50 for completion. A preferred side can
  add a bonus on passing boards. Weights sum to 100. For cl-13 they are 40, 50 and
  10, for cl-14 they are 35, 45 and 20. A passing board on the other side earns 90
  or 80 respectively. The search stops at the first pass.
- **Controls.** No credit is given for merely stopping. An exhausted control requires
  all allowed plans to fail only on coverage. Early termination is inconclusive. A
  passing control is an unexpected result and needs inspection.

Success rate and mean score use all feasible tasks, including execution errors at
zero. Recovery uses feasible cases that failed on the first measured attempt and
had a retry budget. When this denominator is empty the rate is null. Controls have
their own counts. Usage totals include completed cases, including controls, and
exclude missing observations. Scripted planners report null token counts.

`bench run` exits with 0 on a completed experiment even when some feasible cases
were missed. Exit 1 flags a passing control or a verification mismatch. Exit 2 flags
execution errors or invalid inputs.

## Recorded experiments

KiCad 10.0.8 · one observation per case per policy · same allowed plans and
attempt limits. Each row links to its measured results.

| Policy | First try | Final | Recovered | Mean points | Controls exhausted |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Fixed order](fixed.json) | 4/15 | 9/15 | 5/11 | 74.68 | 3/3 |
| [Track density](density.json) | 13/15 | 15/15 | 2/2 | 100.00 | 3/3 |
| [DeepSeek Flash with feedback](feedback.json) | 9/15 | 15/15 | 6/6 | 100.00 | 2/3 |

The density rule solved the same 15 tasks with fewer first-attempt misses.
On cl-18 both it and DeepSeek recovered from 90.47% on F.Cu by selecting
B.Cu and reaching 91.73%. On cl-12 the model stopped after two of four
allowed plans. That control is inconclusive, even though exhaustive verification
independently establishes that no allowed plan works.

The DeepSeek record combines three disjoint batches (cl-09/10, cl-17/18,
then the other 14 cases), one attempt sequence per case. The provider reported
153,515 input tokens and 28,691 output tokens over 94 model requests. First-try
counts are observations within those runs. There was no separate single-attempt
model experiment. These data cannot establish a causal benefit from feedback
or a model advantage over rules. The dataset is useful for catching behavioral
and scoring regressions. More diverse circuit families and repeated trials
would be needed for generalization claims.

Four policies are available. **Fixed** uses the declared order. **Density** prioritizes
the smallest permitted clearance, then a preferred layer if specified, then the layer
with less estimated signal routing. Ties retain the declared order. **Single** gives
a model one approved trial. **Feedback** gives the model the case budget. Each
policy uses the same inspection, approval boundary, KiCad adapter and scoring code.

![DeepSeek Flash run with per-case measurements and links to board reviews](overview.png)
