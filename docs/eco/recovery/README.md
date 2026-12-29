# When the only placement probe finds no clear pair

[中文说明](../../zh.md) · [Search transfer](../transfer/README.md) · [Archive](summary.json) · [Statistics](statistics.json)

In v0.7.7 the standalone solver stopped twice on ORBIT. A single obstacle,
D2, conflicted with R4 at three different offsets. All six pairs shared one
of those offsets. We tested whether a solver could continue from that evidence
without requesting another placement check.

![Recovery results and board views](report.png)

## Paired offline experiment

Three boards × three preferences (reserve space for A, B or neither) give nine
matched starts. Each policy runs in a fresh session. The MCP observation, six
probe locations and complete responses match the archived controls from
[v0.7.6](../search/summary.json) and [v0.7.7](../transfer/summary.json).
All policies take the first clear pair when available. Only the initial decision
after an all-blocked probe changes.

| First action if all six conflict | Passed | Submissions | Boards graded | Passed on blocked starts |
|---|---:|---:|---:|---:|
| Stop (original solver) | 7/9 | 14 | 13 | 0/2 |
| Exclude the six pairs | 9/9 | 18 | 15 | 2/2 |
| Also exclude individual offsets with fixed conflicts | 9/9 | 18 | 15 | 2/2 |

All seven clear starts reproduced the entire original sequence in both arms.
An abstention costs a loss. Each extrapolated position costs a real submission,
including placement failure. No second probe, hidden routing, calibration solution,
live model, or successful run from another arm is available to the controller.

## How the first proposal changes

The [selector](../../../src/copperloop/eco/paired/fallback.py) builds the same
public geometry pool as the original search. Both variants drop inspected pairs.
Only the last variant excludes a component offset when the probe establishes
overlap with a fixed part or clearance failure against non-pad copper. An interaction
between the two moving parts alone never blacklists an individual offset.

Both variants minimize a length estimate in millimetres. The loss adds five times
the combined excess over the length and skew limits, the absolute difference,
the cost of entering the last half-skew of headroom, and 10% of the longer length.
Ties favour clearance to the slots, then smaller squared displacement. The first
proposal routes longer estimated spans first. Subsequent feedback and corrections
use the unchanged v0.7.6 policy. A success ends the session, with a hard cap of
four explicit proposals. If no legal candidate remains, the policy stops.

Both ORBIT preferences led to the **same** two submissions. The extra exclusions
reduced the candidate pool from 15,869 to 15,393 but did not change the choice.
R4 at grid offset `[-2, -8]` still overlapped D2, one step beyond the known
collisions. The next submission passed with R4 at `[-1, -8]`. The two recoveries
share one board and one path. This shows a benefit from continuing, with no
observed benefit from the extra exclusions on this sample. The design was informed
by the earlier failures. It is a regression study on known boards.

## Reproduce

```sh
# Read the archive and recompute the policies and metrics without KiCad or a key
uv run copperloop eco report docs/eco/recovery/summary.json

# Verify the observations, placement checks, routing and grades with KiCad
uv run copperloop eco replay docs/eco/recovery/summary.json

# Run all 27 deterministic MCP sessions, or restrict to the two affected starts plus neutral
uv run copperloop eco recover --jobs 3
uv run copperloop eco recover --case E12
```

Open the printed index and follow a board link. The local report supports comparison
at the same preference, including zero submissions. Replay with KiCad CLI 10.0.8
matched 50 attempts (nine distinct board/proposal combinations), including 43 grades.
Policy digests and the schedule are stored with the raw archive. The command exits
successfully after an audited study even when a planned abstention scores zero.
Unexpected execution failures and mismatched evidence fail the audit.
