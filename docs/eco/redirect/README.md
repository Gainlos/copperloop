# One last turn after a failed translation

[中文说明](../../zh.md) · [Plan](plan.json) · [Calibration](calibration.json) · [Trials](summary.json) · [Statistics](statistics.json)

**No measured lift on the four new size combinations.** Both policies
pass 76/76 starts there, without triggering the new branch. On the
four combinations used to design the change, the last turn recovers
13 failures. Every recovery uses the same proposal on E14-48.

| Probe conditions on one thermostat | v0.7.23 passes | Last turn enabled | Turns tried | Submissions per arm |
|---|---:|---:|---:|---:|
| New · 0.4/0.6, 0.6/0.4, 0.8/0.6, 0.6/0.8 mm | 76/76 | 76/76 | 0 | 220 |
| Known · 0.4/0.4, 0.4/0.8, 0.8/0.4, 0.8/0.8 mm | 63/76 | 76/76 | 13 | 233 |

![Paired rerun with separate results on new and previously measured fixture sizes](report.png)

## What the solver can infer from the third rejection

The first three submissions stay identical. When a joint translation
selected by the [previous recovery rule](../persistence/README.md) moves
a fixed-component collision from one mover to the other, there is no
evidence that returning to the first collision will help. With one
submission left, consider both 90° rotations of the failed common
offset about the **original** positions. This preserves distance and
relative placement. Component orientations remain fixed.

The solver rejects previously probed or submitted pairs, known fixed
collisions, and options that violate public placement constraints.
It ranks any alternatives by estimated channel length difference,
then longest channel, then coordinates. If none qualifies, it retains
the previous policy. There is no extra validation call before committing.

On E14-48 P04, R1 first overlaps U1 twice. On the third attempt both
components go 1 mm left, moving the overlap to R6 and D2. On the last
attempt both move 1 mm up from their original positions. The independent
check gives 81.142 points with no DRC errors or opens.

## How to read the result

- The [plan and solver](https://github.com/Gainlos/copperloop/commit/7cf2fadbd5e6f51a54245bd54b8a155701085fd1)
  were committed before the comparison. Only the four new combinations
  enter the primary transfer comparison. All conditions share one known
  PCB. Each label gives the square side lengths for R1 and R6 in that order.
- The previous [size study](../sizes/README.md) supplied the regression
  cases. The baseline reproduces its recorded recovery arm. For the
  earlier five-board panel an offline test checks the trigger at every
  recorded prefix of all 95 recovery sessions. None takes the new branch.
- Across the eight conditions, the 906 submissions contain 42 distinct
  proposals and 16 distinct passing proposals, counting each size separately.
  KiCad graded 291 submissions. All other 615 failed placement.
- The host independently regraded the original witness on all eight
  fixtures. The policy receives only the public view, one six-pair probe
  and its own feedback. Each arm gets at most four submissions. This
  comparison exercises deterministic solvers without model calls.
- Equal-distance turns can only help when a perpendicular offset of that
  length remains legal. Rectangular fixtures can require different travel
  along the two axes. That is a separate test of the rule's boundary.

## Reproduce

```sh
uv run copperloop eco report docs/eco/redirect/summary.json --audit-jobs 4
uv run copperloop bench fetch
uv run python docs/eco/sizes/calibrate.py runs/new-cross-checks --cross
uv run copperloop eco replay docs/eco/redirect/summary.json --audit-jobs 4
uv run copperloop eco redirect --jobs 4
uv run pytest -q tests/test_eco_redirect.py
```

The size cards retain the probe index. Select E14-48 P04 and switch
between submissions three and four to inspect the collision and recovery.
