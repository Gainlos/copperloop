# Geometry and grader audit · v0.9.3

**Five false obstacle warnings disappeared on the 17 labeled paths.** All seven legal routes passed the existing verifier. All twelve negative examples failed for the expected reason. The actual board acceptance rules and gap limits are unchanged.

[Geometry contract](GEOMETRY.md) · [Reviewed labels](../../../src/copperloop/evaluation/grader_cases.json) · [Native results](audit.json) · [Direct and MCP controls](controls.json) · [Previous study](../v092/README.md)

## Two independent questions

1. **Does the map indicate a front-copper intrusion?** Each of 17 simple routes has an explicit clear/intrusion label. The old diagnostic measured overlap with a merged obstacle map. The new one measures length inside individual open regions. The self-intersection and out-of-window cases lack measurable accepted chains and are excluded from this comparison.
2. **Does the actual board pass?** Each fixture has a fixed expected outcome and, where applicable, required failing checks. The host checks input validity, rebuilds admitted routes on fresh copies and runs KiCad 10.0.8 with refill and DRC. It then verifies preservation, connectivity, topology and the geometric reference limit. A different failure cause is reported separately from false acceptance and false rejection.

| H2 fixture | Merged overlap (mm) | Open intrusion (mm) | Reference gap (mm) | Grade |
| --- | ---: | ---: | ---: | --- |
| Shared-edge witness | 0.737500 | 0 | 0 | Pass |
| Alternate routes shifted north or south | 0.737500 | 0 | 0 | Both pass |
| Initial trace and solver trace | 0.737500 | 0 | 0.480000 | Both fail projection |
| Left or right jog inside the pad | 0.820343 | 0.670343 | 0 | Both fail DRC |

A false obstacle warning is a discrepancy in the planner's input. The older verifier already accepted the legal H2 witness. The two successful MiniMax sessions in v0.9.2 used that same witness, counted here once. Other positives include alternative geometries. Negatives include invalid input, a self-intersection, oblique segments, real clearance failures and DRC-clean reference failures. These are selected regression cases and cannot estimate errors in an unseen population.

All three public boards are development data for this protocol. The 12 local controls produced identical submissions and grades to the earlier controls. Five distinct routes were independently replayed. The solver still fails H2, so the results do not demonstrate improved task success, reduced token use or a cause for any prior model timeout. No new model evaluation was run.

## Reproduce

Run from the checkout with KiCad CLI 10.0.8. The first command downloads pinned sources if absent. Subsequent commands below require no provider or network. Choose fresh study and audit destinations.

```sh
uv run copperloop eval fetch
uv run copperloop eval audit --out runs/geometry-audit.json --check docs/evaluation/v093/audit.json
uv run copperloop eval export H2 --out runs/h2-open.json
uv run copperloop eval export H2 --legacy-map --out runs/h2-merged.json
uv run copperloop eval run --profile open --out runs/open-controls
uv run copperloop eval report docs/evaluation/v093/controls.json --out runs/open-report.html
uv run copperloop eval replay docs/evaluation/v093/controls.json --out runs/open-replay.html
```

The audit writes its evidence before signaling misclassification or archive drift. Exit 0 means matching labels and, when specified, a matching archive. Exit 1 indicates label failures without an archive mismatch. Invalid invocation or a mismatched archive returns 2. `report` checks recorded grades, map digests, tool replies and statistics offline. `replay` also rebuilds the native maps and submitted boards. The archive is a consistency check without an authenticity guarantee.

## Protocol selection

- `eval export` and `eval harbor` use the new geometry by default. Both support `--legacy-map`.
- Select **`--profile open`** for v0.9.3 plans and studies. A study without a profile keeps its historical defaults. The old 20k profile and previous archives remain reproducible.
- The optional live mode keeps the four-model cohort, independent breakers, 20,000 output ceiling per request, 24,000 reported-token check before the next action, four actions and two submissions. It reuses the frozen v0.9.2 E14 two-tool transport preflight. The receipt certifies the provider check only. Formal direct and MCP sessions both use open maps. Neither live preflight nor live run is part of the commands above.
- Compare future model runs separately. The new maps have more boundary information and a different prompt length. For H2 the compact serialized view grew from 5,335 to 10,183 characters. These counts are not token estimates.
