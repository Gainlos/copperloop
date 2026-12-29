# When is a common offset justified?

[中文说明](../../zh.md) · [Unrestricted policy](../translate/README.md) · [Raw evidence](summary.json) · [Counts](statistics.json)

On the same four development boards the new guard recovers all 15 lost
starts. Both solvers spend **221 submissions**. No threshold, route cost or
submission limit changed.

![Shared probe, actual collisions, rejected common move and both resulting routes](report.png)

| Board | Repeated contact | Both movers blocked | Changed paths | Gains | Losses |
|---|---:|---:|---:|---:|---:|
| RP2040 | 18 | 19 | 1 | 1 | 0 |
| Flight | 9 | 19 | 10 | 10 | 0 |
| Orbit | 15 | 19 | 10 | 4 | 0 |
| MIDI4MiSTer | 19 | 19 | 0 | 0 | 0 |
| Passed starts out of 76 | 61 | 76 | 21 | 15 | 0 |

## What changed

The [guard](../../../src/copperloop/eco/paired/bilateral.py) examines the last
failed placement. A rigid move is eligible only if **each** movable component
overlapped a fixed neighbour in that one submission. Two contacts on one part,
a collision between the two movers, or hits accumulated across submissions
are insufficient. The earlier repeated-contact and reduced-motion requirements
still apply. Otherwise the v0.7.14 solver keeps control.

In the guarded trajectories there were 56 opportunities for a rigid move.
37 were suppressed on the first three boards, including multiple occasions
within one run. The remaining 19 were taken on the MIDI board. Ignoring policy
labels, every guarded trajectory matches v0.7.14 on the first three boards
and v0.7.16 on MIDI. Eleven starts per arm pass immediately. We observed
56 distinct proposals across both arms and 239 physical grades in 442 trials.

The guard was designed **after** inspecting the v0.7.16 regressions. This is
a regression check across 19 probe conditions per board. It provides no
independent estimate of performance on an unseen PCB. In particular all MIDI
successes share one final solution.

## Reproduce

```sh
uv run copperloop eco report docs/eco/bilateral/summary.json
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/bilateral/summary.json
uv run copperloop eco bilateral --jobs 4
```

Report regeneration needs no PCB or model. Replay rechecks every probe and
re-routes unique proposals. The live board comparison invokes KiCad directly
with one probe of six position pairs and up to four submissions per arm.
