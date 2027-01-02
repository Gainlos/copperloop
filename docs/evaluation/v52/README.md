# What does a single preflight buy?

[Protocol](PLAN.md) · [Evidence by draft and arm](summary.json) · [Participant](../../../src/copperloop/revisionlab/participant.py)

Twelve drafts cover four public development orders from three projects. There were four valid alternate designs, four intentionally disconnected leads and four previously recorded masked proposals. The 36 decisions and nine extra protocol controls were repeated from scratch. The two batches produced identical decisions, query records and saved board fingerprints. Each batch required 12 preflights and 18 unique native grades. Repeated byte-identical deliveries reuse one fresh grade within a batch.

| Policy | Confirmed passes / 12 | Recovered / 7 comparable faults | Changed / 4 clean | Changed values | Changed an unflagged channel's geometry | MCP calls |
|---|---:|---:|---:|---:|---:|---:|
| Report only | 4 | 0 | 0 | 0 | 0 | 24 |
| Recompute everything | 11 | 7 | 4 | 4 | 4 | 153 |
| Revise flagged channels | 10 | 6 | 0 | 0 | 0 | 100 |

One additional faulty draft is disputed in all arms. Change counts exclude that draft. The preliminary single-batch passes were 4, 12 and 11. Each batch had 12, 12 and 11 submissions. The paired summary counts 11, 11 and 10 submissions after withholding disputes. All nine injected responses caused the participant to decline after the two required reads. No actual scheduler timeout was needed to test this behavior.

The local policy kept the original BOM and the unaffected channels. It refused CTL01-pull/masked because a starved thermal relief could not be assigned to a new channel. Full recomputation repaired that case. The difference in calls includes four avoided searches on healthy drafts and the refusal. On recognized faults, local revision still computes a complete candidate before merging. These are deterministic mechanisms on enriched development cases. They give no estimate of field failure rates or model performance.

## Evidence disagreement

Seven drafts were identical across all evidence. Four more met only the predeclared comparisons for exact open contacts or the PWR10 solder-mask pair. For PWR05-pull/masked, the preflight diagnostic started with `00fb027039d7` in the first run and `5b021132485e` in the second, with the same saved board `03480846e626…`. A later local replay reproduced both complete digests by swapping only the two items of one solder-mask bridge. The exception in this protocol did not cover that board. All three arms on that draft stay disputed. The experiment cannot certify universal repeatability.

```sh
uv run --frozen copperloop revise check docs/evaluation/v52
for run in 1 2; do
  uv run --frozen copperloop revise screen docs/evaluation/v52 --guest "$GUEST" --image "$NATIVE" --out "runs/preflight-$run"
done
uv run --frozen copperloop revise compare docs/evaluation/v52 runs/preflight-1 runs/preflight-2
```

The archive check trusts recorded KiCad and ngspice observations. Comparing fresh runs with a dispute returns 2. Supply the [minimal guest](../v50/README.md), local native tool image and the [three verified development inputs](../v47/README.md) for fresh work. No live model is used.

## Review one local draft

Use a complete v47 export as DRAFT. Proposing checks its scope, runs a new physical preflight and issues one attempt. A retained draft still needs engineering review. Staging reads both copies, runs independent native acceptance and reports edits, blockers, a 15-minute expiry and a fingerprint. Identical or failing candidates are blocked.

```sh
uv run --frozen copperloop revise propose docs/evaluation/v52 CTL01-cc "$DRAFT" --guest "$GUEST" --image "$NATIVE" --out runs/edit
uv run --frozen copperloop revise stage docs/evaluation/v52 CTL01-cc "$DRAFT" runs/edit/candidate --image "$NATIVE" --out runs/inspection
```

Review the bill, changed files, channels and the proposal in the inspection directory. Retain the printed fingerprint separately. Only an explicit decision can select a changed copy. Use `--reject` in place of `--approval "$APPROVAL"` to export the original. The decision reruns both grades. Any change to an accepted proposal, grade or image invalidates it. A rollback after adoption reproduces the original in another new directory. No command overwrites the source or authorizes manufacturing.

```sh
uv run --frozen copperloop revise decide docs/evaluation/v52 CTL01-cc "$DRAFT" runs/edit/candidate runs/inspection --image "$NATIVE" --approval "$APPROVAL" --out runs/selected
uv run --frozen copperloop revise revert docs/evaluation/v52 runs/inspection --approval "$APPROVAL" --out runs/restored
```

In a separate local copy exercise, an open CTL01-cc control changed only channel 0. A simulated approval selected a copy that passed independent verification after reopening. The rollback matched the input file by file. No measured participant had approval rights. Fingerprints bind local content and do not authenticate a human identity.
