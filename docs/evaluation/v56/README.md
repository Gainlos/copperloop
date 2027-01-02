# Global power recognition still rejected valid copies

[Method](PLAN.md) · [Controlled readings](summary.json) · [Initial setup failure](../v55/README.md)

After changing the schematic check, **16 of 32 decisions were confirmed with the required reason**. The original 24 submissions were byte-identical to the [previous study](../v53/README.md). All 24 native receipts and all unrelated static checks matched. Eight additional control copies challenge the ground correction. Two distinct shuffled dispatches reproduced all 32 decisions.

| Submission type | Cases | Native inspection | Static review |
|---|---:|---|---|
| Equivalent edits | 12 | Accepted | All falsely rejected as dangling ground |
| Wrong assembly or original load | 8 | Rejected | All rejected for the intended cause |
| Wrong series value | 4 | Rejected | Detected the electrical defect, also reported a spurious ground issue |
| Moved ground symbol | 4 | Netlist mismatch | Detected the disconnected terminal |
| Wrong ground value | 4 | Netlist mismatch | Detected the value conflict |

The static reader now checks an embedded global power definition before accepting a project-local ground symbol. It then requires **every** ground, including preserved schematic-only ground contacts, to connect locally to a terminal associated with a board component. That rule is too strong. Existing power flags are an example of a valid schematic connection outside that component set. The extra ground error on the four electrical failures also prevents confirmation, even though both readers rejected them.

This selection was made after finding the first reader's failure. No new independent project was added. Regression repair should keep the full graph and old-symbol preservation checks, restrict the incremental contact test to newly introduced grounds, and repeat all 32 cases. Broader comparison remains suspended.

## Reproduction

```sh
uv run --frozen copperloop concordance check ground docs/evaluation/v56
for run in 1 2; do
  uv run --frozen copperloop concordance screen ground docs/evaluation/v56 --image "$NATIVE" --out "runs/ground-$run"
done
uv run --frozen copperloop concordance compare ground docs/evaluation/v56 runs/ground-1 runs/ground-2
```

The check command audits stored records. The fresh exercise requires the [three admitted development projects](../v47/README.md) and the local native image. The compare command returns 2 for these unresolved differences. The earlier builder error prevented dispatch and is counted separately from the two completed batches.
