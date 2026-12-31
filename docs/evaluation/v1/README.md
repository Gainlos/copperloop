# CopperLoop 1.0 · Paired input study

**The H2 reference gap fell from 0.48 mm to zero only when the grid search could see the legal pad exit.** The short dogleg solver still missed the target with the corrected map. Running the grid search on the historical map also missed it. All three projects are public development data.

[H2 model study](H2.md) · [Stable CLI and data contract](CONTRACT.md) · [Control archive](controls.json) · [Schema](../../../src/copperloop/evaluation/paired.schema.json) · [Grading regressions](../v093/README.md)

## Read the evidence

From a checkout with [uv](https://docs.astral.sh/uv/) and Python 3.11 or newer, install the locked dependencies. The following checks work without KiCad, model credentials or board downloads.

```sh
uv sync --locked
uv run copperloop --version
uv run copperloop eval check docs/evaluation/v1/controls.json
uv run copperloop eval report docs/evaluation/v1/controls.json --out runs/paired.html
```

Open `runs/paired.html` in a browser. Select H2 and the grid policy. Toggle the four input cards to see how its chosen path changes. The cyan dashed outline shows queried rectangles. The host draws the whole reference map for analysis even when the policy requested a smaller area.

For an independent reconstruction, install KiCad CLI 10.0.8. The first command retrieves three public projects at pinned commits and checks file digests. Later commands use the local cache.

```sh
uv run copperloop eval fetch
uv run copperloop eval verify
uv run copperloop eval audit --out runs/grade-audit.json --check docs/evaluation/v093/audit.json
uv run copperloop eval replay docs/evaluation/v1/controls.json --out runs/paired-replay.html
uv run copperloop eval plan --profile paired --out runs/new-study
uv run copperloop eval run --profile paired --out runs/new-study
```

## Four inputs

| ID | Delivered initially | Optional model action | Local inspection policy |
| --- | --- | --- | --- |
| `legacy` | Historical merged polygons and task brief | Submit | No query |
| `open` | Independent open interiors and task brief | Submit | No query |
| `mcp` | Brief only | `inspect_window` requests both maps | Full window once |
| `region` | Brief only | `inspect_region` requests any valid rectangle, including the full window | Terminal envelope expanded by 0.6 mm once |

Compare `legacy → open` for the map representation bundle, `open → mcp` for the acquisition step, and `mcp → region` for query granularity. The first contrast changes polygon packing, boundary treatment, precision and the accompanying instruction. The others change tool descriptions and may change the actions taken. The experiment cannot isolate any one token, polygon or prompt phrase. Both direct inputs support submission without a query. An autonomous agent may also submit without inspecting a map in either MCP condition.

Queries use absolute millimetres and a minimum 0.05 mm span on each axis. A 0.01 mm clipping guard keeps an artificial crop edge out of the selected rectangle. When rounding would alter the original geometry there, the host retains the intersecting polygon. Fragments can extend beyond the rectangle. Only its interior and boundary are covered by the response contract. Each region is derived from the same public map without a witness, hidden board state or grade.

## Deterministic results

Each cell is one submission. Entries are measured unsupported length in millimetres unless the saved board failed a base check. Bold values passed every gate.

| Task | Policy | Legacy | Open | MCP full | MCP region |
| --- | --- | ---: | ---: | ---: | ---: |
| E14 | Naive | 1.127748 | 1.127748 | 1.127748 | 1.127748 |
| E14 | Dogleg | **0.89026** | **0.89026** | **0.89026** | **0.89026** |
| E14 | Grid | **0.851** | **0.851** | **0.851** | **0.851** |
| H1 | Naive | **0.0** | **0.0** | **0.0** | **0.0** |
| H1 | Dogleg | **0.0** | **0.0** | **0.0** | **0.0** |
| H1 | Grid | **0.0** | **0.0** | **0.0** | **0.0** |
| H2 | Naive | DRC failed | DRC failed | DRC failed | DRC failed |
| H2 | Dogleg | 0.48 | 0.48 | 0.48 | 0.48 |
| H2 | Grid | 0.48 | **0.0** | **0.0** | **0.0** |

The controls produced **23 passes across 36 sessions**, representing just **seven distinct submitted routes** across three projects. Naive passed 4 of 12, dogleg passed 8 of 12 and grid passed 11 of 12. Full and regional MCP returned the same grades for all nine policy and project combinations. These repetitions measure protocol consistency, with no inference about performance on unseen projects.

| Project | Direct legacy | Direct open | MCP full | MCP region | Regional reduction vs full MCP |
| --- | ---: | ---: | ---: | ---: | ---: |
| E14 thermostat | 1,781 | 2,780 | 2,812 | 2,110 | 25.0% |
| H1 clock | 2,656 | 3,998 | 4,045 | 1,154 | 71.5% |
| H2 vibration monitor | 5,325 | 10,173 | 10,213 | 7,391 | 27.6% |

Counts are compact JSON characters in the initial spatial payload plus successful map responses, including repeated queries. Direct payloads flatten the brief. The v0.9.3 documentation counted the nested view. Counts exclude instructions, history retransmission and submission feedback. They do not measure billed tokens. A live agent can request several rectangles and exceed the full-map size.

## Why H2 changed

H2 contains an engineered opening in a real board. Its 0.30 mm trace leaves the pad exactly between adjacent clearance envelopes. The old union hides 0.7375 mm of legal travel. The new input keeps contact with those boundaries legal. The historical solver considers at most two bends. The new rectilinear A* search found a three-bend route with the same 12.9625 mm total length as the one-bend fallback. Both passed DRC. Only the three-bend route met the 0.10 mm reference requirement.

[Grid search](../../../src/copperloop/evaluation/grid_search.py) uses the original window to place the grid and includes exact terminal coordinates. A query restricts that lattice without moving it. Each edge must avoid the selected obstacle map. Search penalizes uncovered length and bends, prunes paths beyond the length and gap limits, retains up to two labels per directed state and stops after 8,000 expansions. If it finds no eligible route it calls the corresponding dogleg policy. The bounded heuristic offers no optimality or completeness guarantee.

The host rebuilds accepted waypoint sequences on fresh KiCad projects, refills zones, checks connectivity, protected structures and route geometry, then measures unsupported centreline length outside pads. This is a geometric proxy. Electrical impedance, EMI and actual current distribution require separate analysis.
