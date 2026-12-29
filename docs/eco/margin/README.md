# Does one more grid step predict an obstacle?

[中文说明](../../zh.md) · [Original recovery](../recovery/README.md) · [Evidence](summary.json) · [Statistics](statistics.json)

The ORBIT failures in v0.7.8 involved the same fixed part at three consecutive
offsets. The first extrapolated proposal collided one step beyond the last hit.
We tested a soft penalty at the ends of a run of collisions.

| Probe family | Matched conditions | All six blocked | Changed first proposals | Passed, exact → margin | Attempts, exact → margin |
|---|---:|---:|---:|---:|---:|
| Original search preferences | 9 | 2 | 2 | 9 → 9 | 18 → 16 |
| New local probes | 24 | 18 | 0 | 8 → 8 | 88 → 88 |
| Combined | 33 | 20 | 2 | 17 → 17 | 106 → 104 |

The two saved submissions come from the same known ORBIT solution. The change
made **no difference** to any new local trajectory. All eight local starts passed
on ORBIT and all sixteen failed on RP2040 and FLIGHT. Counting conditions as
independent boards would overstate the evidence.

![Paired probe stress test](report.png)

## Protocol

- The first three starts on each board use the original A, B and neutral
  shortlists. For the other eight, choose one of the two moving components
  and one of four grid centres (±4, ±4). From the public geometric pool, take
  the six closest distinct offsets for that component. Choose its partner by
  the original length loss. Use squared distance, then loss and offset to sort.
  All 24 additional starts were generated without querying placement legality.
- Each arm has one six-pair probe and at most four explicit submissions.
  The control reproduces v0.7.8 fixed-conflict exclusions. Both policies use the
  first clear pair when possible. If every pair conflicts, the new policy adds
  one grid step (0.25 mm of ranking cost) per component immediately beyond two
  adjacent, collinear overlaps with the same fixed part. These positions remain
  eligible. The penalty is a heuristic, not a clearance measurement.
- Both policies use the same subsequent advice and untouched KiCad checks.
  They run separately against the local engine, without MCP transport or a model.
  A regression test compares all nine original controls to the v0.7.8 MCP
  observations, probes, actions and grades. The [ranking and generation code](../../../src/copperloop/eco/paired/margin.py)
  is hashed in the design alongside the earlier policies.

On local starts the RP2040 control hit placement failures 19 times and the FLIGHT
control hit routing failures 23 times. A useful next experiment would reconsider
positions when the same small region or routing order repeatedly fails.

## Replay

```sh
uv run copperloop eco report docs/eco/margin/summary.json
uv run copperloop eco replay docs/eco/margin/summary.json
uv run copperloop eco margin --jobs 3
```

The first command audits and renders the comparison offline. The second uses
KiCad to verify all probes and distinct proposals. The third reruns the 66
solver sessions. Add `--case E10` to that command to select one board.
In the report, choose a cell and step through either side independently.
The archive contains 210 submissions, 70 grades and 36 distinct board/proposal
combinations. KiCad CLI 10.0.8 reproduced all of them.
