# How far should a joint move travel after a copper-only rejection?

[中文说明](../../zh.md) · [Plan](plan.json) · [Trials](summary.json) · [Counts](statistics.json) · [Independent checks](../aspect/calibration.json)

The new branch recovers all **18 known failures** on BX. Every recovery
uses the same successful proposal. These are development results on
four previously measured fixture conditions on one thermostat PCB.

| Condition | Equal-distance rule | Adaptive travel | Submissions per arm | Distinct proposals / passing |
|---|---:|---:|---:|---:|
| AX · change R1 width | 19/19 | 19/19 | 55 | 5 / 2 |
| AY · change R1 height | 19/19 | 19/19 | 68 | 6 / 2 |
| BX · change R6 width | 1/19 | 19/19 | 73 | 8 / 2 |
| BY · change R6 height | 19/19 | 19/19 | 55 | 5 / 2 |
| Total | 58/76 | 76/76 | 251 | 24 / 8 |

![The final submission on the narrower R6 fixture](report.png)

## Why a different step count helps

On BX the R6 fixture is 0.6 mm wide and 0.8 mm high. A three-step move
to the left clears that fixture, but R1 is too close to a /GND via and
track. A three-step move up would still hit the fixture. Four 0.25 mm
steps up clear both fixtures and pass the independent check with
81.142 points, zero DRC errors and zero opens.

The policy uses only the public view and the current session. On the
last attempt, after a joint recovery move failed solely on track or via
clearance, it searches both signs of the axis perpendicular to the
dominant displacement. Tied axes keep the old behaviour. The search
excludes known blocked positions, previously probed or submitted pairs
and candidates outside public geometry constraints. Combined squared
displacement must remain below the earlier independent move. Rank by
distance, estimated channel imbalance, longest channel and coordinates.
No additional probes or grading calls are available.

## Evidence and limitations

- The [frozen decision code](https://github.com/Gainlos/copperloop/commit/671882669a41ae852d7d2afdcceaa86388f74405)
  used one six-pair probe and at most four submissions per arm. A report
  field name collided with the policy name during aggregation. Renaming
  that event to `axis_change` allowed the original recordings to be
  audited and replayed without changing decisions or measurements.
- All control runs reproduce the [previous experiment](../aspect/README.md).
  All starts have identical first three submissions where available.
  134 submissions reach KiCad and pass. 368 placement rejections are
  preserved. Distinct proposals are counted separately per condition.
- An offline prefix check on the earlier 95 five-board and 152 square
  fixture sessions finds no activation. Additional unmeasured geometry
  is needed to show an independent benefit. No model calls were used.

```sh
uv run copperloop eco report docs/eco/transverse/summary.json --audit-jobs 4
uv run copperloop bench fetch
uv run python docs/eco/sizes/calibrate.py runs/new-controls --aspect
uv run copperloop eco replay docs/eco/transverse/summary.json --audit-jobs 4
uv run copperloop eco transverse --jobs 4
uv run pytest -q tests/test_eco_transverse.py
```
