# Can a solver hold on to a routable placement?

[中文说明](../../zh.md) · [Previous restart policy](../restart/README.md) · [Archive](summary.json) · [Statistics](statistics.json)

Keeping one component fixed after a near miss improved **24/33 to 31/33** at
the same 106 submissions per arm. There were eight gains, one regression and one
shared failure. All ten differences occurred after the initial submission.

| Case | Global restart | Refine after a skew miss | Submissions per arm |
|---|---:|---:|---:|
| E10 · RP2040 | 3/11 | 9/11 | 41 |
| E11 · FLIGHT | 10/11 | 11/11 | 36 |
| E12 · ORBIT | 11/11 | 11/11 | 29 |

![Paired replays including the lost original preference](report.png)

## Decision rule

The [refinement policy](../../../src/copperloop/eco/paired/refine.py) keeps the
lowest-skew submission whose only failed criterion was skew. It retains the
longer channel's placement and the routing order. The shorter component can
move to offsets from the original six pairs or a fresh neutral geometric shortlist.
Both channels are routed and measured again from the starting board. The longer
channel's realised track length may change.

We skip tried pairs and known fixed conflicts, favour clear pairs, then intact
neutral candidates, then recombinations. Within each tier, the ranking adjusts
measured length by the change in geometric estimates. Excess length incurs a
penalty. If no suitable revision exists, the v0.7.10 decision rule applies.
Every proposal counts, including rejected placements. Both arms receive exactly
one six-pair placement check and at most four submissions.

## What the aggregate hides

- On E10 P07, skew was 1.146 mm, then a placement failed. Returning to the
  earlier board's longer-channel position and changing only the shorter side
  reduced skew to **0.763 mm** on submission three.
- On E10 P01, retaining the longer side ruled out a clear alternative that would
  have passed in the previous run. The new policy used four slots and failed.
  On E10 P05 both approaches exhausted their budget.
- Local probes improved from 15/24 to 23/24. The original preferences dropped
  from 9/9 to 8/9. These are 33 previously seen conditions on three boards.
  The regression needs further testing before changing the default solver.

## Reproduce

```sh
uv run copperloop eco report docs/eco/refine/summary.json
uv run copperloop eco replay docs/eco/refine/summary.json
uv run copperloop eco refine --jobs 3
```

Open the printed HTML index to inspect individual positions and feedback. The
offline study uses the same board engine as the previous comparison. No model
or credentials are needed. A test checks all v0.7.10 controls against their
archived rows. KiCad CLI 10.0.8 rechecked every probe and distinct proposal
across the 212 submissions, including 107 grades.
