# Incremental ground contacts and inherited schematic symbols

[Method](PLAN.md) · [Every paired decision](summary.json) · [Previous misclassifications](../v56/README.md)

Two fresh static reviews on the **same 32 development submissions** accepted 12 equivalent edits and rejected 20 defects with the required causes. Both dispatches matched. All 32 retained the original non-schematic checks and their reported causes. Sixteen had already been confirmed, twelve had suffered false rejection and four had an extra spurious objection. The prior sixteen remained confirmed.

The full schematic still undergoes symbol, wiring and network preservation checks. The change concerns a single extra question. Does each new global ground touch an actual device terminal before global names merge? An existing schematic-only reference can be connected to a power flag and have no corresponding physical component locally. Requiring each such original reference to have a PCB terminal rejected otherwise valid changes. Removing, moving, duplicating or overlapping an old ground remains prohibited.

| Test group | Submitted | Independently confirmed |
|---|---:|---:|
| Equivalent re-identification, reordering or wire splitting | 12 | 12 accepted |
| Incorrect resistance, population or existing bias | 12 | 12 rejected |
| New disconnected ground or conflicting value | 8 | 8 rejected |

The native receipts come entirely from [v56](../v56/README.md), including two matching KiCad and ngspice qualification batches where electrically applicable. **No new native run** is counted for this exercise. The static implementation now has direct knowledge of this class of issue and saw four unmutated development proposals and their ground controls during debugging. These are regression results from four interventions on three familiar projects. Passing them establishes no general error rate, cross-framework comparison or manufacturing approval.

```sh
uv run --frozen copperloop anchoring check docs/evaluation/v57
for run in 1 2; do
  uv run --frozen copperloop anchoring screen docs/evaluation/v57 --image "$NATIVE" --out "runs/contact-$run"
done
uv run --frozen copperloop anchoring compare docs/evaluation/v57 runs/contact-1 runs/contact-2
```

Check audits the stored comparison. Screen reconstructs the controlled files from the [public development sources](../v47/README.md), checks byte identities, and runs static review in the same network-disabled worker environment. Use `concordance screen ground` with v56 to repeat the physical part separately.
