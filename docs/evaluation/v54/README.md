# A reproducible explanation for two disputed board readings

[Method](PLAN.md) · [Full and paired checks](summary.json)

Eight controlled submissions from four development orders were rebuilt and graded twice. Seven pairs of full records were identical. The last pair, PWR05-pull/masked, differed in the presentation order of two objects in one solder-mask bridge. For these two objects, sorting by UUID made the entire set of diagnostics reproducible. The four full proposals still passed. The four masked proposals still failed.

| Masked proposal | Two-item bridges | Distinct order combinations | Historical digests observed | Changed pairs in new runs |
|---|---:|---:|---:|---:|
| CTL01-cc | 5 | 32 | 1 | 0 |
| CTL01-pull | 6 | 64 | 1 | 0 |
| PWR05-pull | 7 | 128 | 2 | 1 |
| PWR10-cc | 1 | 2 | 2 | 0 |

Each archived witness includes sorted bridge records, occurrence counts, raw order indicators and digests of all other diagnostics. The auditor reconstructs the exact original hash before examining permissible reorderings. The comparison also binds the receipt, freshly saved original and candidate boards, physical gates and any simulation results. In negative tests changing a UUID, position, count, severity, diagnostic text, gate or saved board does not reconcile.

All 32 related historical observations were accounted for. They comprise 16 complete v51 grades, eight v52 grades of masked originals and eight corresponding v52 preflights. These concern eight submissions, with several observations per copy. The earlier [v51](../v51/README.md) and [v52](../v52/README.md) reports retain their original decisions. Observing a difference first and explaining it later makes this a diagnostic study. No new board passed by normalization.

```sh
uv run --frozen copperloop concordance check pairs docs/evaluation/v54
for run in 1 2; do
  uv run --frozen copperloop concordance screen pairs docs/evaluation/v54 --image "$NATIVE" --out "runs/pairs-$run"
done
uv run --frozen copperloop concordance compare pairs docs/evaluation/v54 runs/pairs-1 runs/pairs-2
```

Check verifies the archive offline. Screen requires the three [admitted development sources](../v47/README.md), KiCad 10 and ngspice in the local grading image. Pair witnesses are collected during the very same saved-board run as the qualification. No protected source project or absolute path is stored here.
