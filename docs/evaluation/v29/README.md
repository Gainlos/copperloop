# A numerical review for one P01 submission

[Prospective policy](PLAN.md) · [Full population study](../v23/NUMERICS.md) · [Implementation](../../../src/copperloop/expansion/reviewed.py) · [Regression tests](../../../tests/test_precision.py)

The original grader emitted one unresolved result for 672 choices. The [first precision review](../v23/README.md) required a complete catalogue. This additional command works on a single patch. It always runs the original grader on a fresh board first. The grade in `evidence/grade.json` stays available, even when the final decision changes.

```sh
copperloop expansion grade-reviewed P01 patch.json --out /reports/review
copperloop expansion check-grade /reports/review
```

The first command requires KiCad 10.0.8 and ngspice 44.2. It returns 0 for a pass, 1 for a measured failure or invalid patch, and 2 for no verdict or an operational error. The second command checks a completed local review against its full evidence folder. It returns 0 for a consistent archive, including a valid failed design. It reads saved CAD, simulation logs and brackets offline. An invalid input has no saved board to recheck. To get the original behavior use `expansion grade`. Existing benchmark rewards remain unchanged.

| Fresh control | Initial | Reviewed | Points replayed |
|---|---|---|---:|
| 0400 | verification conflict | electrical failure | 3 |
| joint | pass | pass | 0 |
| gap | physical failure | physical failure | 0 |
| unchanged | missing feature | missing feature | 0 |

0400 changed one measurement, at index 2132. The original scalar output was 4.2 V, exactly the threshold. Interpolating the finest recorded waveform gave 4.199999969679493 V. This numerical distinction is only meaningful within the specified idealized benchmark. It cannot establish physical accuracy at nanovolt scale. All three near-limit probes were replayed at three step sizes. An unstable decision leaves the grade unresolved. Tests cover missing or reordered probes, an altered board, an unsupported patch and a deliberately unstable bracket. These are known development regressions.
