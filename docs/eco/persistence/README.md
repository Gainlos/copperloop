# Recover a common move after two one-sided failures

[中文说明](../../zh.md) · [Plan](plan.json) · [Paired runs](summary.json) · [Counts and triggers](statistics.json)

On the five development boards the additional fallback recovers **18 starts**
and loses none. All gains come from the thermostat. All 18 recoveries reuse
**one** successful proposal. The earlier [held-out failure](../thermo/README.md)
informed this rule, so these results measure regression on known geometry.

![Replaying the third submission on E14, with the obstructed courtyard enlarged](report.png)

| Board | Starts passed, bilateral → fallback | Submissions | Distinct proposals across both arms |
|---|---:|---:|---:|
| E10 RP2040 | 19 → 19 | 70 → 70 | 19 |
| E11 Flight | 19 → 19 | 64 → 64 | 16 |
| E12 ORBIT | 19 → 19 | 49 → 49 | 8 |
| E13 MIDI | 19 → 19 | 38 → 38 | 5 |
| E14 Thermo | 1 → 19 | 73 → 55 | 7 |
| Total | 77 → 95 | 294 → 276 | 55 |

The original 76 starts keep their entire submission sequences. The 95
control runs reproduce the archived bilateral results in
[v0.7.17](../bilateral/summary.json) and [v0.7.22](../thermo/summary.json).
Both arms pass 12 starts on the first submission. Placement rejections
drop from 157 to 121. Routing failures stay at 19. The number of boards
sent to KiCad rises from 118 to 136, so fewer submissions do not imply
less grading work.

## Decision and cost

1. Keep the [bilateral rule](../bilateral/README.md) and its search order.
   A fallback requires two consecutive placement failures at different
   offsets of the affected mover. The latest collision must involve only
   one mover hitting fixed components.
2. Require both reports to include the same mover and fixed neighbour,
   plus a matching pad-clearance violation on that mover with the same
   obstacle type and named net. These are independent symptoms. The
   feedback does not establish which component owns the offending copper.
3. Try the existing compact common translation only when the six probe
   pairs are blocked and the translation is untried and reduces total
   squared displacement. It consumes a submission. Without a qualifying
   move, the old policy makes the decision.

On E14, R1 keeps overlapping U1 while its pad is too close to a /SDA track.
The new policy tries a joint 0.75 mm move upwards on attempt three and
passes the independent check in all 18 affected starts. P13 passes first
under both policies. The earlier less restrictive translation policy took
**39 submissions** on E14. Waiting for confirmation costs 16 extra attempts
on this board. The benchmark does not yet establish whether this delay
protects other unseen designs.

## Reproduction

The [frozen policy and plan](https://github.com/Gainlos/copperloop/commit/9d8ed3d96f504fda6aaa6582555d5c614b5ba385)
precede the measurements. Every arm gets one identical six-pair probe
and up to four submissions on a fresh input. These are deterministic
solver runs with KiCad 10.0.8, without model calls. The archived calibration
and courtyard overlays are unavailable to the policy.

```sh
uv run copperloop eco report docs/eco/persistence/summary.json
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/persistence/summary.json
uv run copperloop eco persistence --jobs 3
uv run pytest -q tests/test_eco_persistence.py tests/test_eco_thermo.py
```

Report generation checks the policy trace offline. Replay remeasures all
probes and each distinct proposal on its original board, checking every
record including failures. For the report, run
`uv run python docs/eco/persistence/geometry.py PATH_TO_BENCH` on the
five-board run directory to regenerate the nearby fixed outlines. They
are added during rendering only.
