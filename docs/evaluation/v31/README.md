# Identical boards, different outcomes

[Retrospective plan](PLAN.md) · [Full identity groups](lineage.json) · [Requirements](../v27/README.md) · [Manufacturing evidence](../v30/README.md)

Of 57 controls from seven work orders, 55 retain a saved PCB fingerprint. D01/unknown and W01/joint-unsupported were rejected before this evidence existed. The 44 freshly exported boards exactly match their earlier KiCad board digests. Eleven controller trials link to these same board bytes. The joins leave **31 distinct board files**. Identical board bytes do not imply identical programs or briefs.

Five groups include both successful and unsuccessful products.

| Same board | What changed | Outcome |
|---|---|---|
| D04/joint → D05/prior_joint | Earlier voltage check | 4.961881 V at 20 µs, below 4.975 V |
| D04/alternate → D05/prior_alternate | Earlier voltage check | 4.959982 V at 20 µs, below 4.975 V |
| D05/joint → P01/unchanged | A second supply output became mandatory | Existing function preserved, new port absent |
| D02/joint → W01/joint | Controller program | Hysteresis failed 21 of 80 conditions, persistent confirmation passed |
| D02/alternate → W01/alternate | Controller program | Hysteresis failed 32 of 144 conditions, persistent confirmation passed |

Of 36 controls passing the artwork instrument directly, 13 met the full product requirements. CAM checks cannot certify the other 23. These counts include repeated boards. At file level 27 of 31 distinct boards passed CAM. A single product verdict per unique file would erase the five mixed groups above.

## Partition sensitivity

Give each work order to one of two named, nonempty partitions. Each shared saved file joins all work orders using it. Keeping the connected groups together leaves zero valid assignments out of 126. Excluding blank and simple direct-link controls leaves four groups and 14 assignments. D02 stays with W01 and D04 stays with D05 and P01. D01 and D03 can stand alone under this one rule.

These counts are retrospective evidence about this control collection. Different board digests may still share a topology, source project or template. Excluding starter controls does not turn development artifacts into a blind test. New evaluations should reserve unseen, project-disjoint families before inspecting solutions.

```sh
uv run --frozen copperloop suite lineage docs/evaluation --out runs/lineage.json
uv run --frozen copperloop suite check-lineage docs/evaluation
```

Each command validates the ledger and CAM records, recomputes the board joins and checks both split policies. They use recorded measurements and do not run native engines.
