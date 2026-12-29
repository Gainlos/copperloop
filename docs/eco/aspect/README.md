# What survives when one square fixture becomes a rectangle?

[中文说明](../../zh.md) · [Plan](plan.json) · [Calibration](calibration.json) · [Submissions](summary.json) · [Statistics](statistics.json)

The frozen [equal-distance turn](../redirect/README.md) recovers **13 starts**
on a new rectangle and never triggers on the **18 shared failures**. The
two patterns occur on the same thermostat board. Changing the height at R1
and changing the width at R6 expose different failure mechanisms.

![Single-axis changes on E14, with matched submissions and minimum travel](report.png)

| Condition | R1 width × height (mm) | R6 width × height (mm) | Previous recovery → turn | Turns taken | Submissions per arm | Distinct proposals / passing |
|---|---|---|---:|---:|---:|---:|
| AX | 0.6 × 0.4 | 0.8 × 0.8 | 19 → 19 | 0 | 55 | 5 / 2 |
| AY | 0.4 × 0.6 | 0.8 × 0.8 | 6 → 19 | 13 | 68 | 7 / 2 |
| BX | 0.4 × 0.4 | 0.6 × 0.8 | 1 → 1 | 0 | 73 | 7 / 1 |
| BY | 0.4 × 0.4 | 0.8 × 0.6 | 19 → 19 | 0 | 55 | 5 / 2 |

Each row has 19 paired starts. Overall the policies pass 45/76 and
58/76 with 251 submissions each. Across both arms 103 submissions reach
KiCad and pass. The other 399 fail placement. Counts of distinct proposals
are computed separately per condition.

## Two outcomes at the same probe index

- **AY / P04**. The third attempt moves both parts four steps left.
  The collision shifts from R1 to R6. A four-step upward move now clears
  both fixtures and passes the independent checks. The other twelve
  recoveries use this same proposal.
- **BX / P04**. The third attempt moves both parts three steps left.
  R1 violates clearance to a /GND track and via. There is no overlap
  with a fixed component. The collision does not switch movers, so
  the rule falls back to the previous policy. Its last submission
  collides with U1 again.
- **Geometry matters independently of the trigger.** Three steps are
  0.75 mm. This clears 0.6 mm horizontally but falls short of the 0.8 mm
  vertical requirement. On BX, an upward axis move needs at least four
  grid steps just to clear the fixtures. There is no guarantee of a clean
  route. Of 18 shared failures, 17 try the same left translation and one
  also moves a step up. All 18 report the same copper-only conflict on
  attempt three.

## Experiment boundary

The [frozen plan](https://github.com/Gainlos/copperloop/commit/7e3859a9ad54e92ecdf523e7785d792c93e638a9)
changes one dimension of E14-48 at a time to 0.6 mm. All four work orders
were new to these policies. The positive corners, remaining dimensions,
routing constraints, solver files and independent grader stay fixed.
The original feasibility witness passes all four host-only calibrations.
Each arm gets a single matched probe with six pairs of positions and
up to four submissions. This is a deterministic within-board experiment
without model calls. Additional boards would be needed to assess transfer
to different layouts.

```sh
uv run copperloop eco report docs/eco/aspect/summary.json --audit-jobs 4
uv run copperloop bench fetch
uv run python docs/eco/sizes/calibrate.py runs/new-rectangles --aspect
uv run copperloop eco replay docs/eco/aspect/summary.json --audit-jobs 4
uv run copperloop eco aspect --jobs 4
uv run pytest -q tests/test_eco_aspect.py
```

To inspect only the shared failure condition, run
`uv run copperloop eco aspect --case E14-48-BX`.
