# Can the test data catch a missing requirement?

[Scope](PLAN.md) · [All 64 subsets](sensitivity.json) · [Reviewed fixed designs](../v23/NUMERICS.md) · [Implementation](../../../src/copperloop/expansion/sensitivity.py)

Across the same 672 P01 designs, 27 met all six gates. Eight different subsets produce that exact same passing list. One of them retains just the addition, startup and accessory-fault requirements. **The other requirements lack isolated counterexamples on this one catalogue.** Removing them from the actual acceptance rules would go beyond the evidence. The interactive power report can switch any subset on and off without altering a recorded grade.

| Omitted gate | Violations anywhere | Incorrect new passes if omitted alone | Example |
|---|---:|---:|---|
| Existing sensor operation | 448 | 0 | — |
| Added port in normal operation | 351 | 44 | 0071 |
| Cold start | 517 | 20 | 0083 |
| Original output near-short | 504 | 0 | — |
| Accessory fault | 518 | 30 | 0009 |
| Procurement | 48 | 0 | — |

A design may violate multiple gates. The second column therefore overlaps. Each count in the third column isolates exactly one failure. Using only nominal electrical tests with procurement would additionally pass 0096, 0123, 0147 and 0163.

An opposite mistake would require a match to the known joint solution, 0149. Of the 27 designs that passed the original requirements, six other designs share one of its two new component values. Twenty share neither. An exact answer key would reject 26 valid alternatives in this bounded catalogue. These are selected component combinations on one board, with a fixed layout per tap. They say nothing about how often a model would find them.

```sh
uv run --frozen copperloop expansion sensitivity docs/evaluation/v23/census/refined \
  --out runs/sensitivity.json
```

This reconstructs the reviewed measurements and checks the identity, purchase result, gate coverage and verdict of every design. A fresh simulation is unnecessary. The report generator checks the result against the pinned diagnostic before rendering it.
