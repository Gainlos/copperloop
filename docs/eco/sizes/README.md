# Which fixture changes break the recovery?

[中文说明](../../zh.md) · [Plan](plan.json) · [Feasibility](calibration.json) · [Trials](summary.json) · [Counts](statistics.json)

**The side that grows matters.** On the thermostat, shrinking the R1
fixture to 0.4 mm and enlarging R6 to 0.8 mm leaves 13 starts unsolved.
Reversing those sizes passes all 19. Both dimensions are square side
lengths measured in mm.

| R1 | R6 | Bilateral passes | Fallback passes | Fallback triggers → immediate passes | Submissions, control → fallback | Distinct proposals / passing |
|---:|---:|---:|---:|---:|---:|---:|
| 0.4 | 0.4 | 1/19 | 19/19 | 18 → 18 | 73 → 55 | 7 / 2 |
| 0.4 | 0.8 | 1/19 | 6/19 | 18 → 5 | 73 → 68 | 8 / 2 |
| 0.8 | 0.4 | 1/19 | 19/19 | 18 → 18 | 73 → 55 | 7 / 2 |
| 0.8 | 0.8 | 1/19 | 19/19 | 18 → 18 | 73 → 55 | 7 / 2 |

Across 76 paired starts the new arm gains 59, loses none and shares 13
failures with the control. All 67 submitted boards reaching KiCad pass.
The other 458 submissions fail placement. Distinct proposals are counted
within each size combination. These starts share the **same PCB** and
can converge on identical actions.

![R6 hits D2 on the third submission for E14-48 P04](report.png)

## Why P04 fails while P01 passes

- In E14-48, two consecutive R1 collisions with U1 and /SDA clearance
  violations trigger a joint translation. P01 already saw a collision
  for R6 four grid steps left. It instead tries four steps upward and passes.
- P04 has no evidence against either direction. Both move the pair 1 mm.
  The old ranking prefers left because it predicts a smaller channel
  length difference, about 8.01 versus 8.20 mm. These estimates guide
  search. Only the independent check determines acceptance.
- Left collides with D2 at R6 and violates /GND clearance at R1. This
  changes the contact signature. The fourth attempt returns to the
  original R1 conflict. The same failure occurs on P04–P11, P14–P15
  and P17–P19. The successful upward action is known only from separate
  starts. No information was shared between them.

## Controls

The [preregistered design](https://github.com/Gainlos/copperloop/commit/f16db6217fcd13c7015d97e4646a76fbf58468f2)
keeps both policies and the grader from [v0.7.23](../persistence/README.md).
At the positive-X, positive-Y corner of each original courtyard, vary
the side independently from 0.4 to 0.8 mm. The 0.25 mm grid requires
at least two or four steps along a clearing axis, respectively. The
previous 0.6 mm centre condition is excluded from these counts.

The host rechecked the previous [feasibility witness](../thermo/calibration.json)
on all four variants before evaluation. It passes each one. The solver
cannot access that check. The 19 probe generators are the same across
conditions, although the actual sites can vary with the slots. Within
each pair the two arms receive identical observations, one batch of six
site pairs, and at most four submissions. No model calls were used.

```sh
uv run copperloop eco report docs/eco/sizes/summary.json
uv run copperloop bench fetch
uv run python docs/eco/sizes/calibrate.py runs/new-size-checks
uv run copperloop eco replay docs/eco/sizes/summary.json
uv run copperloop eco sizes --jobs 4
uv run pytest -q tests/test_eco_sizes.py
```

Use the size cards to compare the same probe index across conditions.
For a single variant add `--case E14-48` to the sizes command.
