# When should the solver leave a local neighbourhood?

[中文说明](../../zh.md) · [Original probe stress test](../margin/README.md) · [Archive](summary.json) · [Statistics](statistics.json)

The same 33 probes and initial submissions produced **17 → 24 passes**.
All seven gains came from FLIGHT. They converged to one final solution, so the
count measures robustness to different starting probes on that board. This is
a development comparison on previously examined cases.

![Matching initial decisions, with the first divergence highlighted](report.png)

| Board | Passed before → after | Submissions before → after | Graded before → after |
|---|---:|---:|---:|
| E10 · RP2040 | 3 → 3 | 41 → 41 | 19 → 27 |
| E11 · FLIGHT | 3 → 10 | 36 → 36 | 5 → 12 |
| E12 · ORBIT | 11 → 11 | 27 → 29 | 11 → 11 |

All nine original preferences produced identical paths. On the 24 local probes,
20 paths diverged and passes increased from 8 to 15. None of the previous
successes failed. The two extra ORBIT attempts matter when comparing costs.

## Decision rule

After a placement failure, a routing failure without an earlier blocking trace,
or two consecutive routing failures, [the restart policy](../../../src/copperloop/eco/paired/restart.py)
considers the public neutral shortlist. It skips submitted pairs, failed probes
and offsets ruled out by fixed obstacles or a failed net with no earlier blocker.
The first remaining pair is submitted with the longest estimated spans first.
If the shortlist runs out or the last result was a full grade, the solver uses the
previous feedback rule. A single routing failure caused by an earlier trace still
allows a priority change.

The alternative shortlist is calculated from the observation. No second placement
probe is allowed. Each attempted pair uses a submission, including collisions.
The solver never receives hidden placement results or a reference solution. All
66 deterministic sessions ran independently through the local engine. We checked
the control arm against the prior archive, including every failed proposal.

On E10, more trials reached grading, but the four-submission budget still ran out
on all eight local probes. On P04 a global move got within 1.614 mm of equal lengths
on submission two. The next move returned to the original routing bottleneck.
This suggests testing whether the solver should retain a routable candidate when
the only remaining failure is length matching.

## Reproduce

```sh
uv run copperloop eco report docs/eco/restart/summary.json
uv run copperloop eco replay docs/eco/restart/summary.json
uv run copperloop eco restart --jobs 3
```

Open the printed index. Each cell starts at the first difference when one exists.
Use the next-divergence button or inspect individual submissions on either side.
No API key is required. KiCad CLI 10.0.8 replayed 210 submissions, including
85 grades and 39 distinct board/proposal combinations. The report checks the
expected schedule, probe equality, solver actions and common prefixes.
