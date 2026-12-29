# Keep verified routing priority and leave flat length regions

[中文说明](../../zh.md) · [Preceding experiment](../safeguard/README.md) · [Archive](summary.json) · [Statistics](statistics.json)

**56 of 57 known starts passed** compared with 52 for the previous solver.
Only five paths changed. The four gains include three starts that converge to the
same RP2040 solution. No prior pass was lost. These are deterministic development
results from three boards, with no new model sessions or unseen boards.

![Four gains and one unresolved condition](report.png)

| Case | Prior → new passes | Prior → new submissions |
|---|---:|---:|
| E10 · RP2040 | 16 → 19 | 72 → 70 |
| E11 · FLIGHT | 17 → 18 | 64 → 64 |
| E12 · ORBIT | 19 → 19 | 49 → 49 |

## Changes to feedback handling

The [policy](../../../src/copperloop/eco/paired/recall.py) uses only observations,
the original six probe results and feedback from that session.

1. When two consecutive skew-only misses have identical measured channel lengths,
   try a different short-side offset from the neutral shortlist. Maximise its
   minimum distance from earlier offsets, retaining the other component and order.
   On E10 P05, P12 and P14 the final length difference was 0.763 mm against a
   1 mm cap.
2. If a failed net was blocked by an earlier trace and reversing their order
   yielded a graded board at those same positions, avoid undoing that priority.
   Use the single-channel revision when available or keep the verified order on
   the proposed pair. On E11 P10 the fourth submission passed at 1.597 mm.

Both policies ran on the 57 conditions from v0.7.12. A regression test compares
all controls with the earlier archive. The first submissions match. A placement
failure still costs a slot. No additional probe, router call or relaxed check was
used to choose the revisions. The two changes are measured jointly.

## Remaining failure

On E11 P13, the third submission lengthened the shorter channel from 6.551 to
7.022 mm. The other component stayed in place but its channel also lengthened
from 8.705 to 8.988 mm. The last move changed the measured length by just
0.000001 mm. Final skew was **1.965836 mm** against the 1.65 mm limit. A future
experiment can account for the effect of moving one component on both routes.

## Reproduce

```sh
uv run copperloop eco report docs/eco/recall/summary.json
uv run copperloop eco replay docs/eco/recall/summary.json
uv run copperloop eco recall --jobs 4
```

The HTML report jumps between the five divergent paths. Every run uses one
six-pair placement probe and at most four submissions. Across 114 sessions,
KiCad CLI 10.0.8 replayed 368 submissions, 53 distinct board/proposal combinations
and 197 grades. These commands require no model credentials.
