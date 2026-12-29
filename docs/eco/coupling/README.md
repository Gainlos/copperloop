# When moving one component lengthens both routes

[中文说明](../../zh.md) · [Previous experiment](../recall/README.md) · [Archive](summary.json) · [Statistics](statistics.json)

The new policy passed **57/57 known conditions** against 56/57 for v0.7.13.
Only the fourth decision on FLIGHT P13 changed. Both offline solvers used 183
submissions and reached grading 98 times. These are repeated conditions on three
development boards. There is no new model run or independent validation board
in this experiment.

![Paired comparison with signed changes in both channels](report.png)

## Why P13 was difficult

| Submission | Channel A (mm) | Channel B (mm) | Difference (mm) |
|---|---:|---:|---:|
| 1 · both arms | — | — | Net 2 obstructed by 4 |
| 2 · reordered | 6.551245 | 8.704949 | 2.153704 |
| 3 · only A moved | 7.021955 | 8.987792 | 1.965837 |
| 4 · retain B | 7.021956 | 8.987792 | 1.965836 |
| 4 · joint revision | 7.107742 | 8.704949 | **1.597207** |

Submission three lengthened the short channel by 0.470710 mm. The other
component stayed fixed, but its route grew by 0.282843 mm. The net reduction
in skew was just **0.187867 mm**. In the joint arm the final board met the
1.65 mm limit, with zero DRC errors and opens and an independent score of 84.258.

## What was changed

The [controller](../../../src/copperloop/eco/paired/coupling.py) compares two
consecutive skew-only misses under the same routing order. It reacts when only
the shorter component moved, both channels grew and the shorter one is still
shorter. It looks through the public neutral shortlist in rank order and
allows the previously stationary component to move inside the convex hull of
its observed legal positions. A line or a single point supplies no evidence
outside that line or point. Known bad offsets and tried pairs are skipped.
If no candidate qualifies, the previous policy decides.

The hull is a search heuristic. It cannot prove the combined placement legal.
The controller must submit the proposal for a real check. The grader, router,
one probe of six pairs and cap of four submissions are unchanged.

An earlier [development pilot](pilot.json) simply released the stationary
component. Its replacement fourth submission collided with U3 and a track.
That failure informed the experiment. It was never appended to the scored
trajectory or used as a fifth submission. This archive measures a targeted
repair, so it cannot establish generalisation.

## Reproduce

```sh
uv run copperloop eco report docs/eco/coupling/summary.json
uv run copperloop eco replay docs/eco/coupling/summary.json
uv run copperloop eco coupling --jobs 4
```

The first command computes the audit and renders the local report. The second
uses KiCad to reproduce the probes and physical outcomes. The third runs both
policies from scratch. All 57 controls were checked against the v0.7.13 archive.
KiCad CLI 10.0.8 reproduced 366 proposals (44 distinct board/proposal combinations)
and 196 grades. No model credentials are required.
