# Can the verifier identify which requirement failed?

[Scope and severity policy](PLAN.md) · [Requirement ledger](ledger/cards.json) · [Summary](ledger/summary.json)

For 101 deliberately selected controls on 11 work orders, the six original archive checks report 22 complete submissions. A second pass reconstructs each acceptance decision from 1,276 requirements. Of these, 998 were met, 118 failed and 160 were blocked by a prerequisite. Every reconstructed verdict agrees with its original. This checks attribution on the verifier's own evidence. It supplies no independent labels for arbitrary submissions.

| What would have been accepted? | Recorded checks | Accepted at this step | Also passed end to end |
|---|---:|---:|---:|
| Only the DRC gate on D01–05 | 34 of 35 | 27 | 11 |
| Only the analog front end on W01 | 11 of 12 | 9 | 2 |

An invalid catalogue entry blocked one DRC result. An unsupported instruction blocked one analog verification run. In the first row, 16 cases met the DRC gate but failed another requirement, including body clearance, stock or electrical response. All seven front-end passes that failed later either missed timing requirements or exhausted the instruction limit in the delivered function. None of these counts represents an estimate for an agent or a random sample of boards.

## Read one record

A record identifies the originating archive, JSON pointer, task and policy. Each check names the file or files responsible, the line of the participant instructions, the observed status and any prerequisites that prevented measurement. The original text and its digest are stored once per work order. `source` is an absolute JSON pointer within the named archive's summary. Boolean gates are read directly. When the source records only the reached stage, the pointer identifies the status or number of completed probes that proves the stage was reached. The ledger does not infer participant reasoning.

For example, K01/perpendicular has one missing contact connection on L02. The electrical requirements on that lot are blocked. L01 and L03 still have measured results. Compare it with K01/height, which has the same secondary score but has measurable current on every lot. W01/joint-loop fails the controller execution limit. No digital timing result is assigned to that controller.

[PCBA-Bench, Appendix B](https://arxiv.org/pdf/2612.43456) motivates the secondary score bands. The band assignments in this study are a local diagnostic convention. A valid product requires every gate. No original reward, failure class, time budget or engineering limit was changed. A blocked check contributes no extra penalty. Do not compare these control scores with the paper's reported model results.

## Reproduce offline

```sh
uv run --frozen copperloop suite requirements docs/evaluation --out runs/requirements
uv run --frozen copperloop suite check-requirements docs/evaluation docs/evaluation/v27/ledger
```

Both commands validate the six direct control archives and rebuild the ledger. Neither reruns native engines. The scope comprises [blank designs](../v16/README.md), [D05](../v17/README.md), [firmware](../v18/README.md), [indicators](../v19/README.md), [shared power](../v23/README.md) and [replacement](../v25/README.md). The catalogue enumerations, repeated sessions and mutation-only studies remain separate.

## Explore the evidence

```sh
uv run --frozen copperloop suite report docs/evaluation --out runs/benchmark.html
```

Open the local HTML file in a browser. The report validates archived inputs before embedding them. All seven views work offline. The [submission check](../v28/README.md) compares individual conditions and the [manufacturing view](../v30/README.md) reconstructs exported layers. The paired view also includes [board reuse](../v31/README.md). The requirement table links checks to instructions and observed files. Select an R/C pair in the power view or open `#power/0400` to see the numerical review. Compare per-board and joint sourcing under the same budget, inspect repeated trials by project, and switch between the two paired grader audits. These views have different denominators. Counts are never pooled into an overall pass rate.

![Requirement trace and the selected body-clearance failure](benchmark.png)
