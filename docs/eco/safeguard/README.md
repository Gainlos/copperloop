# Should a checked placement outrank a speculative revision?

[中文说明](../../zh.md) · [Incumbent policy](../refine/README.md) · [Evidence](summary.json) · [Statistics](statistics.json)

**Both policies passed 52 of 57 starts.** The new preference fixed E10 P01,
lost E11 P10 and changed the route to failure on E11 P13. Both arms used 185
submissions. A placement check alone could not establish whether the routing
order would work.

![Comparison on original, diagonal and new axial probes](report.png)

| Probe family | Starts | Keep incumbent | Prefer checked | Paths changed |
|---|---:|---:|---:|---:|
| Original preferences | 9 | 8 | 9 | 1 |
| Diagonal neighbourhoods | 24 | 23 | 22 | 1 |
| New axial neighbourhoods | 24 | 21 | 21 | 1 |

The first 33 starts were used to develop the policy. The 24 axial starts were
generated for this evaluation on the **same three boards**. They use eight more
probe batches per board, one for each component and centre at (±4, 0) or (0, ±4)
grid steps. As in the diagonal set, take the six nearest distinct offsets and the
lowest-loss partner for each using public geometry. No placement results were
used to choose the centres.

The [new decision rule](../../../src/copperloop/eco/paired/safeguard.py) activates
only after a skew-only miss. If the incumbent was probe-clear and the proposed
single-channel revision was never checked, prefer a clear alternative from the
original correction heuristic, when available. Keep the incumbent policy if it
has already escaped the probed region. No new probes or submissions were added.

On E10 P01 this admitted a different longer-channel placement and achieved
0.911 mm skew on the fourth submission. On E11 P10, the new choice also changed
the net order, reintroducing a routing conflict. This offset the original gain.
An experiment which only counted original preferences would miss that cost.

## Reproduce

```sh
uv run copperloop eco report docs/eco/safeguard/summary.json
uv run copperloop eco replay docs/eco/safeguard/summary.json
uv run copperloop eco safeguard --jobs 4
```

The HTML report marks the axial probes in blue. The 114 independent solver
sessions used no model. Each had one probe and four submission slots. We
verified all 33 original control paths against the prior archive. KiCad CLI
10.0.8 matched 370 attempts (56 distinct proposals), including 199 grades.
