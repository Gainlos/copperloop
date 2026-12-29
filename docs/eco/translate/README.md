# When does moving both components help?

[中文说明](../../zh.md) · [Frozen control](../coupling/README.md) · [First MIDI run](../holdout/README.md) · [Trials](summary.json) · [Counts](statistics.json)

A repeated collision with a fixed neighbour can push a length-driven search
farther from its starting geometry. Can a shorter, rigid translation unblock
the pair without compromising the three earlier boards?

![All four boards with the shared probe and each submitted attempt](report.png)

| Board | v0.7.14 | Allow translation | Paths diverged | Gained | Lost |
|---|---:|---:|---:|---:|---:|
| RP2040 | 19 | 18 | 1 | 0 | 1 |
| Flight | 19 | 9 | 10 | 0 | 10 |
| Orbit | 19 | 15 | 10 | 0 | 4 |
| MIDI4MiSTer | 0 | 19 | 19 | 19 | 0 |
| Total out of 76 | 57 | 61 | 40 | 19 | 15 |

Each board has 19 deterministic starting probes. The control repeats the
three earlier boards and the fourth board's [transfer failure](../holdout/README.md)
exactly. The intervention is exploratory. The MIDI feasibility check was known
during design. None of these four boards is now held out.

## Repeated collisions

[The rule](../../../src/copperloop/eco/paired/translate.py) requires all six
probed positions to be obstructed and a failed submission to repeat a specific
movable–fixed overlap from the probe or previous failures. It searches offsets
shared by both parts, discarding known obstructions, probed or tried positions,
and moves that fail to reduce total squared displacement. The shortest motion
wins, with estimated length difference, then longest channel length and offset
as tie breakers. The longest estimated editable span routes first. Otherwise
the unmodified control decides. No new probes, trial routing or grader calls
are available to the rule. Both policies have at most four submissions.

All 19 MIDI starts hit fixed neighbours with **both** moving components on
the first submission. The next submission recovers the same geometry in every
case, matching the calibration board's 3.955472 mm difference and 87.659 score.
This is one recovered solution, repeated across starts. In contrast the first
three boards repeatedly hit a neighbour with just one component. On Flight
eight new losses end in placement and two end in routing. An unconditional
response to repeated collisions is risky even when the aggregate count rises.

There are 259 control submissions and 221 treatment submissions, 64 distinct
proposals counted per board, and 220 scored boards. Reports expose the exact
repeated contact and common offset on each intervention. The next test can
require simultaneous evidence on both movable parts before overriding recovery.

## Reproduce

```sh
uv run copperloop eco report docs/eco/translate/summary.json
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/translate/summary.json
uv run copperloop eco translate --jobs 4
```

The first command audits policy and statistics offline. Replay checks the
probes and distinct submissions against the pinned geometry and KiCad.
These runs use the solver directly, without model requests.
