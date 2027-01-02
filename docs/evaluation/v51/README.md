# Does local geometry change the layout?

[Protocol](PLAN.md) · [Paired results](summary.json) · [Observation interface](../../../src/copperloop/fieldwork/queries.py)

A deterministic participant received a work order and queried small parts of an existing board. On each of three public development projects, KiCad and ngspice ran on separate delivery copies after the proposals had been sealed. The four work orders include two on CTL01. The two runs measure reproducibility, giving four paired comparisons per treatment.

| Work order | Local observations | Outline only | Added obstruction |
|---|---|---|---|
| CTL01-cc | Pass | Physical failure | Moved and passed |
| CTL01-pull | Pass | Physical failure | Moved and passed |
| PWR05-pull | Pass | Physical failure | Declined, no layout found |
| PWR10-cc | Pass | Disputed | Declined, conflicting channels |

The twelve attempts used 114 stdio MCP queries per batch. Ten produced deliveries. Six passed. The largest frame occupied 30,790 bytes including framing, below the 32 KiB cap. Omitting local ground and obstacles also changes the participant's assumption about unseen space. The experiment measures that combined effect. The added 1.2 mm square deliberately targets a new test pad. Each unchanged placement would intersect it. Two successful moves on a single source demonstrate a response to the geometry. Neither refusal establishes infeasibility.

All four masked proposals differed from their full counterparts. Only three pairs qualify for the strict change count. On PWR10-cc the two masked submissions, saved boards and failure gates agree, but the post-save diagnostic digests start with `f1b9f035` and `5722f7e9`. A later local investigation reproduced both by reversing the two contact items of a single solder-mask bridge. The preregistered comparison keeps that case disputed. No retroactive equivalence was applied.

## Reproduce

```sh
uv run --frozen copperloop fieldwork check docs/evaluation/v51
uv run --frozen copperloop fieldwork report docs/evaluation/v51 --out runs/observations.html
```

The first command verifies the locked archive, including the disagreement. The second creates a self-contained Chinese report with the queried windows, submitted geometry and costs. Both trust recorded native evidence. The report withholds the disputed geometry. The map is a local overlay and does not reproduce the source PCB.

For fresh work use the admitted [development sources](../v47/README.md), [minimal guest image](../v50/README.md) and an isolated KiCad 10 and ngspice image. Use new destinations. The guest receives no checkout, cache, full PCB, previous answer or feedback.

```sh
uv run --frozen copperloop fieldwork solve docs/evaluation/v51 CTL01-cc --guest "$GUEST" --out runs/proposed
for run in 1 2; do
  uv run --frozen copperloop fieldwork screen docs/evaluation/v51 --guest "$GUEST" --image "$NATIVE" --out "runs/query-$run"
done
uv run --frozen copperloop fieldwork compare docs/evaluation/v51 runs/query-1 runs/query-2
```

The single proposal still needs independent export and verification. A comparison with differing evidence exits 2, as in the archived pair. Review the individual evidence before making any engineering decision. These deterministic development observations establish no model ranking, unseen-board performance or production authorization.
