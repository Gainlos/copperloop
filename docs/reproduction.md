# CopperLoop reproduction guide

[Project overview](../README.md) · [Quickstart](../README.md#quickstart) · [中文复现实验](reproduction.zh.md) · [Changelog](../CHANGELOG.md)

Run these commands from the repository root. Historical studies describe the tools and datasets available at the time. For each study, check its linked protocol before comparing scores. Use fresh output paths. Commands that fetch inputs require network access. Live model calls can incur charges.

<details>
<summary>Stock, measurement and delivery decisions · v1.17–1.18</summary>

## v1.18.8 · Two voltage decisions as KiCad projects

[Compare L177 and L250](evaluation/v115/README.md). Three resistor values change, with no routing change. Both pass the native checks, while the independent static model separates their voltage margins by 1.364262 mV.

## v1.18.7 · Finding faults and selecting the best voltage margin

[Compare four procedures on two development fixtures](evaluation/v114/README.md). Fixed sampling caught every lever violation but chose a design with 1.364262 mV less margin. The two active policies tied on aggregate outcomes and design choices.

## v1.18.6 · Inspect stock-dependent choices offline

[Rebuild the interactive report](evaluation/v113/README.md) for all 175,616 orders. Two enumeration methods agree on 136,935 changes of design as the requested margin rises. All results use one static development fixture.

## v1.18.5 · Eight voltage preferences on the same stock orders

[Inspect a choice and its cost](evaluation/v112/README.md). At 200 mV, evaluating deviations together recovered 945 missed preferences. Mean trace change rose by 0.675 mm per accepted order. These are deterministic comparisons on one development fixture.

## v1.18.4 · Compare real PCB edits with electrical margins

[Trace and via differences](evaluation/v110/README.md) were recovered from 88 previously saved projects. [Five ranking policies](evaluation/v111/README.md) completed the same feasible inventory orders but traded routing changes for voltage margin. Seven regenerated examples matched the estimated geometry in both KiCad versions.

## v1.18.3 · Screen all 175,616 inventories

[Exhaustive replay](evaluation/v108/README.md) found 29 escapes missed by the 256-order sample. [Circuit-guided tests](evaluation/v109/README.md) removed them on this development fixture. Compare six programs and their margin and rewiring costs in an offline viewer. The static results do not establish performance on new products.

## v1.18.2 · From restricted stock to an inspected project

[256 stock orders](evaluation/v106/README.md) included 116 that required a new connection. The eight-test search delivered 254 valid designs but changed the circuit on 101 orders where original wiring was feasible. [80 isolated MCP sessions](evaluation/v107/README.md) traced eight selected orders to real files, preserving errors and review decisions. These are deterministic tests on a single development fixture.

## v1.18.1 · Read decisions back from real KiCad projects

[Thirteen comparator projects](evaluation/v105/README.md) passed native structure checks in both KiCad versions. Four still failed static electrical requirements. An offline viewer compares alternative circuits, worst margins, route changes and native warnings.

## v1.18.0 · Accept alternative comparator networks

[Three reassignable terminals](evaluation/v104/README.md) yielded 12 wiring choices. Nine admit a solution and 268 of the 6,144 circuits passed the static endpoint model. Two independent calculations and two ngspice batches checked the results. The [new plan](evaluation/SYNTHESIS.md) connects these choices to physical files and metered program decisions.

## v1.17.4 · Measure how much the order of tests matters

[All 40,320 orders](evaluation/v103/README.md) gave the same six successful stock dock jobs at 28 measurements. Reuse helped on only 20% of orders for the selected diagnostic group. All 55 lever escapes persisted. This sensitivity study counts orders separately from products.

## v1.17.3 · Inspect a repair from first measurement to saved project

[Eight selected cases](evaluation/v102/README.md) produced 24 matched pairs across two isolated MCP batches. Prioritizing earlier failures repaired three cases per batch, fixed testing repaired one and nominal testing let four faulty designs through. The offline viewer follows each change through the saved files. These are deterministic replays on development cases.

## v1.17.2 · One budget for repair and verification

[Search or verify?](evaluation/v101/README.md) Compare five deterministic programs under shared measurement caps. Prioritizing earlier counterexamples moved ten B05 variants across the deadline. Two additional calls erased that difference.

## v1.17.1 · Saved projects and isolated self-tests

[Seventy-two local sessions](evaluation/v100/README.md) reproduce the offline evidence through 1,296 MCP calls. Eleven distinct projects were refilled with two KiCad versions. The selected examples are development cases.

## v1.17.0 · Self-test budgets on two development circuits

[Where self-tests miss failures](evaluation/v99/README.md). Compare three measurement policies and 64 sample orders against complete endpoint grades. Explore each observation behind an escaped design in the offline report.

</details>

<details>
<summary>Circuit models and product handoff · v1.12–1.16</summary>

## v1.16.6 · VP-AUX public calibration and trace explorer

[Both controls reproduced in each order](evaluation/v98/README.md). The custom project returned no score in either run. Keep both unavailable outcomes. Inspect the two local routing variants in an offline board explorer.

## v1.16.5 · VP-AUX integrated development board

[Two builds, two routing variants, two KiCad versions](evaluation/v97/README.md). A complete editable design with 60 sites, 140 pins and 26 nets. Reverse-side exclusion removed 5.178 mm of projected ground gaps on three traces at the cost of two vias. Geometry only. Manual placement, generated routing, no hardware claim.

## v1.16.4 · Switched two-rail checks under lamp transitions
[A repeated 120-condition experiment](evaluation/v96/README.md) rejects two feedback variants at the upper edge. Both time steps agree on every outcome. Independent imposed-waveform replay checks the passive equations and a missing pulse. Four cases on the selected variant miss a conservative ripple diagnostic.

## v1.16.3 · Input protection and model applicability
[Replay 400 cases](evaluation/v95/README.md) including two bias variants added after the first 208. The original clamp met the voltage gate yet never reached the specified test current. Thermal and semiconductor safe-operating limits remain unresolved. Simulation only.

## v1.16.2 · Observe the actual contact and recovery deadlines
[A paired 40.7 ms relay experiment](evaluation/v94/README.md) records all 61,422 complete cycles per batch. 12 nominal scenarios meet both gates. Two controls show correct lamp behavior but exceed the 5 mA contact limit. Inspect the traces with `copperloop holdbench report docs/evaluation/v94 --out hold.html`. Ideal input rails.

## v1.16.1 · Lamp recovery under lever faults
[Replay complete switching cycles](evaluation/v93/README.md) from two independent batches of 36 simulations. A negative control restores the lamp while drawing 5.38 mA at a shorted lever. A separate relay-delay analysis overturns a narrow static margin. Short windows and ideal rails only.

## v1.16.0 · Thermal control from an order-code palette
[Three selection rules](evaluation/v92/README.md) build terminal-level circuits for a public lamp problem. The closest nominal tail current spans 43.99–57.17 mA under stress. Joint selection holds 45.19–54.29 mA in the static model. Only the sensor changes temperature. No board or safety claim.

## v1.15.4 · The fixed random baseline was unusually low

[Order audit](evaluation/v91/README.md) reproduced all 512 fixed sampling decisions. Uniform permutations yield 180.79 minimum-change successes in expectation, versus the observed 62. Of 2,048 alternate seeds using the same generator, 167 scored at most 62. The original trace stays intact.

## v1.15.3 · What transferred to a different product?

[The same four search clients](evaluation/v90/README.md) evaluated all 512 initial settings on a second product fixture. Linear search found 347 minimum-change solutions, local search found 241. All 96 sampled MCP sessions matched the local census. Both KiCad versions checked each of the 27 feasible target designs. The fixed-sample result is sensitive to its shared order.

## v1.15.2 · An editable window detector

[Five KiCad fixture variants](evaluation/v89/README.md) agree with their schematics. Only two meet the static requirements. KiCad 10 retains thirteen footprint library warnings per board. This is a simulated subsystem, without a complete power stage or vehicle qualification.

## v1.15.1 · Third public product intake

[A passive lever-sense fixture](evaluation/v88/README.md) exposes a logic-correct selection with excessive contact current. Of 512 catalog combinations, 27 pass the local static model. Five probes were checked twice with ngspice. No vehicle qualification or full product score.

## v1.15.0 · Portable measurement search

[Anonymous ordered levels](evaluation/v87/README.md) replace component labels and circuit equations for the client. With sixteen probes, local and linear search each delivered six of nine feasible repairs, on different orders. All six distinct exported projects match previously verified content. New native runs were unnecessary for identical bytes.

## v1.14.3 · Which measurements changed a decision?

[Five offline MCP clients](evaluation/v86/README.md) scored 2, 2, 7, 11 and 12 of 12. Eleven model-based electrical previews corrected four nominal decisions. Full corner enumeration saturated this single-product regression with fewer calls. All nine distinct delivered projects retained the known native limitations.

## v1.14.2 · How many stock changes suffice?

[Twelve development orders](evaluation/v85/README.md) exercise the same saved hub. Across 778 allowed configurations per order, two allow the original, three need one edit, four need two, and three have a checkable conflict. Seven distinct minimum-change projects received fresh dual-version KiCad checks. Eight inherited hole errors remain under KiCad 10. These are local stress limits.

## v1.14.1 · When to acknowledge recovery
A [compiled-controller replay](evaluation/v84/README.md) contrasts ideal signals with simulated voltage inputs. An immediate acknowledgment changes from 36/36 accepted to 0/36. Three injected failures are invisible in the final enable state.

## v1.14.0 · Tracing a shutdown on the saved circuit
The [passive network replay](evaluation/v83/README.md) compares 108 ngspice cases with independent equations. Extra capacitance can delay shutdown. Six simulated trajectories enter the recovery window only briefly. No attribution to upstream grading.

## v1.13.2 · How well did the complete upgrade score?
[Two isolated batches](evaluation/v82/README.md) on the public DW-HUB task scored 0.00 / 0.26 / 1.00 for the empty submission, independent upgrade and reference. This is a single development design. The report links the totals to local evidence without inferring hidden grading criteria.

## v1.13.1 · A routed eight-layer product upgrade
[Two builds](evaluation/v81/README.md) agree on 12 files, 83 fitted parts and 270 pin assignments. KiCad 9 reports no errors. KiCad 10 reproduces eight existing connector clearance errors. Development only.

## v1.13.0 · A stale measurement at a supply transition
The [DW-HUB controller exercise](evaluation/v80/README.md) compares 2,884 digital frames across two emulated instruction sets. A retained failure explains why a fresh voltage sample is needed. Ten software faults are detected. Public development input, no circuit-level grade.

## v1.12.3 · A measured repair desk over MCP

[Four isolated rule clients](evaluation/v79/README.md) made 2, 4, 6 and 6 correct decisions on six related work orders. Both measurement arms delivered five projects and escalated one. Neither needed retries. Explore the changed copper, current budget and actual tool sequence with `copperloop wirelab report docs/evaluation/v79 --out wire.html`. A reverse-order repeat reproduced all 24 traces.

## v1.12.2 · One sense wire per repair

[Six local dispatches](evaluation/v78/README.md) require two keeps, three repairs and one justified escalation. Refill and measure seven distinct project states on the same design. Compare the same hardware under two uncertainty budgets. Hand-authored feasibility witnesses only.

## v1.12.1 · Rotated-strip calibration

[Conforming sheet elements](evaluation/v77/README.md) meet the 0.1% relative error target on all 336 ideal strips. Keep the initial 151 mesh rejections visible. Whole-cell estimates exceed 5% error in 207 settings. Rerun both the analytic study and five related KiCad layouts, or explore the local readout with `copperloop sheetfem report docs/evaluation/v77 --out rotated.html`.

## v1.12.0 · What connectivity misses

[Sheet DC](evaluation/v76/README.md) extracts copper from a freshly refilled KiCad project and compares five pickup and return configurations. Both displaced pickups pass connectivity checks. At 250 mA a remote high-side tap adds an estimated 2.35–2.39 mA with local shunt contacts. A separate calibration coupon exposes a boundary sampling error. Generate the offline interactive view with `copperloop sheetdc report docs/evaluation/v76 --out sheet.html`.

</details>

<details>
<summary>Board integration and engineering review · v1.5–1.11</summary>

## v1.11.3 · What can the returned score explain?

[Limited post-score review](evaluation/v75/README.md) reproduced 0, 1, 0.29, 0.29. No predeclared topic yielded an explicit interpretable status for either design. No cause assigned. See [independent measurement plan](evaluation/INSTRUMENTS.md).

## v1.11.2 · One catalogue substitution, two paired trials

[Dock ECO](evaluation/v74/README.md) changes C2 on one public development design. A deterministic selector tests 4,495 combinations before external scoring. The number of in-range local load-step scenarios rises from 168 to 204 of 216. Original and revised both score **0.29** in both orders, with controls at 0 and 1. Inspect the separate typical DC-bias estimates using `copperloop dockeco report docs/evaluation/v74 --out eco.html`. No new model calls or measured hardware.

## v1.11.1 · Diagnosing the 0.29

[Changing only configuration directories](evaluation/v73/README.md) removed two diagnostic hints but left the 0 / 1 / 0.29 triplet unchanged. A separate simplified transient study exposed voltage sensitivity to capacitor derating and response delay. Explore with `copperloop dockdiag report docs/evaluation/v73 --out surge.html`. These assumptions cannot identify the cause of the external score.

## v1.11.0 · An original four-layer design in a public PCBA-Bench task

[Two calibrated repetitions](evaluation/v72/README.md) on rf-dock gave empty 0, reference 1 and **CopperLoop 0.29** each. Our hand-designed KiCad project had no native errors. Final functional credit remains partial. Inspect the paired evidence with `copperloop dock report docs/evaluation/v72 --out dock.html`. One public development task, no model trials or hardware validation.

## v1.10.2 · Which preflight feedback fixes a design?

On [six feasible panel orders](evaluation/v71/README.md), the same proposal stream delivered **2 with pass/fail, 4 with collision examples**. A separate joint solver delivered all six with more local computation. Two impossible orders ended in deferral in each arm. Use `copperloop panel report docs/evaluation/v71 --out panel.html` for all 131 probes, or submit a Chord project through stdio MCP or a directory. This compares deterministic policies on one product.

## v1.10.1 · One decoder for multiple chords

[Eight joint orders](evaluation/v70/README.md) cover six feasible demands and two with independently checked impossibility certificates. Three proposals that worked one group at a time collided when combined. On this development panel, using six distinct electrical options cost more than routing the six lowest wire bounds.

## v1.10.0 · A playable nine-key panel report

[Build and audit the panel](evaluation/v69/README.md) from the CLI. Compare measured switch ambiguity with a portable C decoder, inspect the two copper layers and try different three-key actions in the offline report. One fixed design covers 11 of 16 known orders. Two templates or a single diode selected per order cover all 16. These are deterministic controls on one synthetic product.

## v1.9.2 · Local order review over MCP

[Run a C7 order](evaluation/v68/README.md) with a persistent stdio service. An MCP client can propose assemblies. Only the host can amend, inspect, reject or explicitly approve a new copy. Each of two matching local drills covered four simulated orders, two exports and thirteen blocked actions or file changes. Nine native project checks in a drill cover just two designs. No new model calls.

## v1.9.1 · Replanning after a change

[Which old decisions still have valid evidence?](evaluation/v67/README.md) After a single source update, 10 of 16 old answers were still correct. Only four remained supported. Refreshing dependent sources matched full rechecking on all 16 while reducing simulated user questions from 16 to four.

## v1.9.0 · Which fact should the agent ask for next?

[Replay an eight-scenario MCP experiment](evaluation/v66/README.md). Two fixed questions support four correct decisions. A rule that first checks shipping scope and then asks about the station or permission supports all eight. It matches asking everything while halving simulated user interruptions. Export two editable KiCad variants from W8 and inspect the assembly differences.

## v1.8.3 · Approve a project and its instrument program together

[Review a complete change](evaluation/v65/README.md), compare the readout and original line before and after, and explicitly accept or reject a local copy. In each of two scripted batches, three approved exports restored byte for byte. A working but unnecessarily invasive edit was blocked. See the [next evaluation plan](evaluation/DECISIONS.md).

## v1.8.2 · Minimum-change probe replacement

[Compare six strategies on three known boards](evaluation/v64/README.md). Checking two part choices and two clocks matched joint search on all 16 feasible starts and deferred the other four. It used 33,312 work units against 155,028. The fixed settings came from development exploration. The study measures modification cost and restraint on known circuits.

## v1.8.1 · External calibration review

[Inspect ten public PCBA-Bench tasks](evaluation/v63/README.md) by category and artifact path. Three historical controls matched on both arms. Seven of twenty attempts had no score. Both synthetic container handoffs worked on every task. The offline report and import comparison keep these separate.

## v1.8.0 · Changing an active component without losing hysteresis
A pin-compatible open-drain replacement passes board checks and still fails to drive the receiver. Across seven feasible briefs on one custom board, part-only, pull-up-only, nominal and endpoint searches passed 0, 1, 3 and 7. A single fixed choice covers at most four. [Explore 3,000 configurations, export a KiCad project and verify the selected BOM](evaluation/v62/README.md). Two inconsistent specifications are reported separately. Deterministic development checks only.

## v1.7.3 · Joint hardware and sampling changes
On four failing starts of one synthetic dual-assembly monitor, editing the sampling program alone recovered one, hardware alone recovered a different one, and deterministic joint search recovered four. The same 112 µs budget can hide very different acquisition errors. [Review the discrete cases, executable ROM and native checks](evaluation/v61/README.md). No new model trials.

## v1.7.2 · One revision on a live MCP workbench

[Open a two-assembly review](evaluation/v60/README.md), choose electrical self-tests and export receipt-bound KiCad projects. In two repeatable development batches, endpoint-guided repair and rebuilding each passed all nine feasible drafts. Nominal checks missed four final failures.

## v1.7.1 · Can the same system deliver three times?

[Inspect all 96 historical model attempts](evaluation/v59/README.md) with the original scores and a separate second opinion. At 80k all eight model–task pairs succeeded at least once, but only three succeeded on all three runs. The two tasks share a carrier.

## v1.7.0 · Two signals, one ADC input

[A two-assembly design review](evaluation/v58/README.md) compares four deterministic strategies on one synthetic carrier. Median-load selection and joint planning both delivered 4/4 feasible orders. Their shared designs differed by 10 mm of added copper and 0.231 percentage points of relative electrical slack. Run `uv run --frozen copperloop multiplex report docs/evaluation/v58 --out twin.html` to inspect the drawings and 100 location pairs offline.

## v1.6.7 · Preserve existing grounds and test the new ones

[Two repeated static reviews](evaluation/v57/README.md) matched earlier native evidence for all 32 known controls. Twelve equivalent copies passed and 20 defects were rejected for the intended causes. The correction retains the complete schematic checks and applies an additional contact test only to new grounds.

## v1.6.6 · Diagnostic order and schematic power checks

A [bounded witness](evaluation/v54/README.md) accounts for 32 earlier observations on eight submissions while leaving all engineering decisions unchanged. [Static power recognition](evaluation/v56/README.md) still rejects valid copies. Its extra contact requirement led to only 16 confirmed outcomes in 32 cases.

## v1.6.5 · Can two readers agree without a design recipe?

A [24-case audit](evaluation/v53/README.md) exposed a static reader that rejected every equivalent edit. The native process accepted 12 equivalents and rejected the 12 defective mates. Both results repeated. Broader comparison remains suspended.

## v1.6.4 · One physical preflight before a local revision

[Three policies shared 12 drafts](evaluation/v52/README.md). Report only, full recomputation and local revision produced 4, 11 and 10 confirmed passes. Each has one dispute. The local policy preserved all four healthy drafts and refused one unlocalized issue. Use `copperloop revise` to propose a copy, review fresh checks, decide and restore.

## v1.6.3 · Planning from local MCP observations

On [four development orders](evaluation/v51/README.md), a deterministic planner passed four with local ground and obstacles available. Hiding these produced three failures and one disputed record. A new exclusion square forced two successful moves and two refusals. Explore the submitted geometry with `copperloop fieldwork report docs/evaluation/v51 --out runs/fieldwork.html`.

## v1.6.2 · Source review and a separate participant runtime

[Graph triage](evaluation/v49/README.md) flags 16/16 known derivatives, but shared two-hop templates trigger the high band in 3/4 tests. All six actual board pairs need manual review. [Two process-boundary runs](evaluation/v50/README.md) compare direct input and MCP delivery with four synthetic markers. The participant selects components only. No held-out data or model is involved.

## v1.6.1 · Recover a lost tool receipt

[Ten local MCP sessions](evaluation/v48/README.md) include 12 controlled process exits. Eight submissions reached review, one was blocked for missing evidence and one stopped with an unknown outcome after three sends. All nine native checks used the same public design. Check receipts offline with `copperloop recover check docs/evaluation/v48`.

## v1.6.0 · Cross-board monitoring on real KiCad projects

[Four public work orders on three boards](evaluation/v47/README.md) pass with a deterministic participant. The new tests catch a VBUS plane change despite a clean DRC and retain two failed reproducibility attempts. Of 23 controls, 20 agree exactly and three require checking the reported items at the same disconnected contacts. Run `copperloop transfer check docs/evaluation/v47` offline. See the [next experiments](evaluation/ITERATION.md).

## v1.5.2 · Which self-tests help a one-edit repair?

[Seven fixed policies](evaluation/v44/README.md) share two public layouts. The full parameter grid contains 4,284 starts, of which only 89 failing drafts are one step from a feasible value. On 24 deliberately stratified starts, full diagnostics passed 15, nominal diagnostics 11 and a nearest-value edit gated by full testing 6. Both independent native runs of the 64 distinct file sets agreed. These are scripted controls on one project.

```sh
uv run --frozen copperloop contrast report docs/evaluation/v44 --out runs/contrast.html
```

## v1.5.1 · Review the exact change an agent submitted

[Studio](evaluation/v43/README.md) exposes eight MCP tools for local geometry, editing, electrical self-tests and submission. Approval and restore stay with the host. Eight scripted sessions survived a process restart. Two approvals, three blocked changes, a rejection, an expiry and a stale draft were recorded separately. All 17 submitted, delivered or restored copies matched their expected independent records.

## v1.5.0 · Add a circuit to a real board

[Review a passive PWM monitor](evaluation/v42/README.md) with participant-defined topology, placement and routing. Two distinct circuits passed nine conditions. Twelve defective deliveries were rejected, including five that passed the physical checks. A missing simulator remained unresolved. The one-pole search also passed in 48 of 256 units. These are repeatable development controls on one project. No models were evaluated.

```sh
uv run --frozen copperloop extend report docs/evaluation/v42 --out runs/extension.html
```

</details>

<details>
<summary>Product screening and blind studies · v1.1–1.4</summary>

## v1.4.1 · A passive change on a real project

[Verify the SNS07 branch](evaluation/v41/README.md) after an editable schematic, PCB and change BOM revision. Two runs of 224 corners each gave identical records. Three of eight part numbers met the electrical fixture, covering two distinct nominal values. No component was approved for production.

## v1.4.0 · Local edits versus full replacement

[Compare 16 matched drafts](evaluation/v40/README.md). A deterministic local policy passed 14 and retained the original route or CSV format in all 14. Full replacement passed all 16, retaining those preferences in nine. Two orders required manual review.

```sh
uv run --frozen copperloop repair report docs/evaluation/v40 --out runs/repair.html
```

## v1.3.1 · Three product families with paired sources

The [second cohort](evaluation/v39/README.md) retained every project in the denominator. This checks the archive and its provenance.

```sh
uv run --frozen copperloop pool check docs/evaluation/v39
```

## v1.3.0 · Which public projects are ready for engineering tasks?

The [first cohort](evaluation/v38/README.md) had two structurally eligible projects among nine. Neither belonged to the development split.

```sh
uv run --frozen copperloop intake check docs/evaluation/v38
```

## v1.2.0 · Review a proposed engineering change

Use the [quickstart](../README.md#quickstart) to inspect recorded changes. To try your own review, start with [a fresh kit and a proposal](evaluation/v37/README.md#从工单到审批的本地演示). Approval is bound to the inspected files.

## v1.1.3 · Can seven simulator errors be resolved?

The [paired audit](evaluation/v36/README.md) resolved seven simulator errors in a parallel analysis of 59 model deliveries and 12 controls. The original scores stand. First check the archive offline.

```sh
uv run --frozen copperloop adjudicate check docs/evaluation/v36
```

The following preflight uses KiCad 10 and public T00 fixtures. Use fresh output folders.

```sh
uv run --frozen copperloop workbench fixtures --out runs/dev-boards
uv run --frozen copperloop workbench preflight runs/dev-boards/clean --out runs/check-clean
```

## v1.1.2 · Does a larger output budget help?

Across [72 new sessions](evaluation/v35/README.md) on the two previously issued briefs, 8/24, 15/24 and 18/24 passed at 20k, 40k and 80k output caps. Only three 80k runs exceeded 40k output tokens. Hidden reasoning was unobserved. [Simulator diagnostics](evaluation/v35/audit.json) remain separate.

```sh
uv run --frozen copperloop budget check docs/evaluation/v35 --lock docs/evaluation/v33/lock.json
uv run --frozen copperloop budget report docs/evaluation/v35 --lock docs/evaluation/v33/lock.json --out runs/budget.html
```

## v1.1.1 · First blind product study

Inspect [the frozen plan](evaluation/v34/plan.json) and [three-repeat outcomes](evaluation/v34/README.md). The two incomplete simulator verdicts count as execution errors in the formal 8/24 result.

```sh
uv run --frozen copperloop cohort check docs/evaluation/v34 --lock docs/evaluation/v33/lock.json
uv run --frozen copperloop cohort report docs/evaluation/v34 --lock docs/evaluation/v33/lock.json --out runs/products.html
```

## v1.1.0 · Can an agent design and deliver a circuit?

[Public challenge and results](evaluation/v33/README.md) · [Schematic](evaluation/v33/demo/submission.kicad_sch) · [Routed PCB](evaluation/v33/demo/submission.kicad_pcb) · [Bill of materials](evaluation/v33/demo/bom.csv) · [Private product commitments](evaluation/v33/lock.json)

The public T00 delivery met all 63 electrical checks. The fixed baseline passed DRC but missed 54. These commands use the saved public answer.

```sh
uv sync --locked
uv run --frozen copperloop blind dev --out runs/t00
uv run --frozen copperloop blind answer runs/t00 --out runs/delivery < docs/evaluation/v33/demo/design.json
```

</details>

<details>
<summary>Stable paired benchmark, H2 evidence and replay · v1.0</summary>

## v1.0.0 · Can the agent see a valid route?

The original H2 trace passes KiCad design rules yet crosses **0.48 mm** of missing reference copper. The older obstacle representation also hides the legal pad exit. A bounded A* search repairs H2 with **zero unsupported length** on the corrected map. The same search on the historical map and the short dogleg solver on either map both miss the target.

[Paired experiment](evaluation/v1/README.md) · [Stable CLI and JSON contract](evaluation/v1/CONTRACT.md) · [Four-model H2 study](evaluation/v1/H2.md) · [19 grading regressions](evaluation/v093/README.md)

### Inspect the benchmark without model access

The report below reads stored KiCad measurements.

```sh
uv sync --locked
uv run copperloop --version
uv run copperloop eval check docs/evaluation/v1/controls.json
uv run copperloop eval report docs/evaluation/v1/controls.json --out runs/paired.html
```

[![H2 grid repair with zero gap, four input modes and the bounds sent to the spatial tool](evaluation/v1/dashboard.png)](evaluation/v1/README.md)

| Three development boards × four inputs | Passed | H2 with the new direct map |
| --- | ---: | --- |
| Naive corner | 4/12 | DRC failure |
| Short doglegs | 8/12 | 0.48 mm unsupported |
| Bounded A* | 11/12 | 0 mm unsupported |

These 36 sessions produced seven unique routes. The H2 opening is engineered. This geometric screen measures reference-plane support, with no simulation of signal integrity or EMI. Inspect the [model evidence](evaluation/v1/H2.md) separately from the deterministic controls.

**Four-model H2 run.** All four models passed preflight. Four of 13 observed standalone sessions produced legal repairs, with three distinct geometries. Nine responses hit the output ceiling. Breakers left 35 of 48 model sessions unrun. None of the three agents that used regional queries started with a smaller map. No condition has enough repeats for a model ranking.

Previous studies remain reproducible. See [the merged-map benchmark](evaluation/README.md), [preflight](evaluation/PREFLIGHT.md), [20k response study](evaluation/v092/README.md) and [boundary audit](evaluation/v093/README.md).

</details>

<details>
<summary>Earlier results · ground fill, reference support and transfer failures</summary>

[Engineering evidence and PCBA-Bench scope](evaluation/DEVELOPMENT.md) · [Scripted revisions](evaluation/v28/README.md) · [Manufacturing export](evaluation/v30/README.md) · [Product verdicts](evaluation/v31/README.md)

[Circuit library](evaluation/v12/README.md) · [Electrical checks](evaluation/v12/ELECTRICAL.md) · [Transients](evaluation/v17/README.md) · [Indicators](evaluation/v19/README.md) · [Second output](evaluation/v23/README.md) · [Joint sourcing](evaluation/v25/README.md) · [Numerical review](evaluation/v29/README.md) · [Gate omissions](evaluation/v32/README.md)

[Agent sessions](evaluation/v11/README.md) · [Scripted MCP](evaluation/v15/README.md) · [Paired comparison](evaluation/v24/README.md) · [Public policies](evaluation/v21/README.md) · [Project controls](evaluation/v14/README.md) · [Harbor](evaluation/v13/README.md) · [Duplicate copper](evaluation/v22/README.md) · [Tolerance](evaluation/v26/README.md) · [Development set](evaluation/v20/README.md) · [Controller](evaluation/v18/README.md)

### v0.8.1 · Grid parity with DeepSeek

On eight known layouts, the grid planner and archived DeepSeek first answers both passed 8/8. The straight-line baseline passed 1/8 despite zero DRC errors or opens.

[Calibration and results](return-path/calibration/README.md) · [Compare routes](return-path/calibration/panel.png) · [KiCad CI](return-path/ci.md)

### E14 · A transfer failure on a fifth board

The guard passed 1/19 starts on the thermostat board. Its predecessor passed 19/19. The later geometric screen found reduced support under one route.

[Thermostat experiment](eco/thermo/README.md) · [Return-path transfer](return-path/README.md#transfer-to-an-archived-pcb) · [Paired replay](eco/thermo/report.png)

### E13 · Zero transfer on a fourth board

Neither frozen solver passed any of 19 starts on MIDI4MiSTer. All 152 submissions failed placement. An independently built legal board passed the same grader at 87.659. The result covers one held-out board with 19 starting probes, and follow-up work on E13 treats it as development data.

[Holdout study](eco/holdout/README.md) · [Failure matrix](eco/holdout/report.png) · [Measurements](eco/holdout/summary.json)

</details>

<details>
<summary>Native pour commands and verifier scope · v0.2–0.4</summary>

### v0.4 · Let the planner choose the pour

The [open planner](planning/README.md) searches near a component through MCP. The [C11 trace](planning/op-01-tools.json) reached 95.46% connected fill. Fetch the pinned inputs before local verification.

```sh
uv run copperloop bench fetch
uv run copperloop plan --project stm32 --near C11 --min-area 48 --min-coverage 85 --max-area 90 --radius 7
uv run copperloop bench verify --suite open
```

### v0.3.1 · Edit copper on real boards

The [real-board suite](real/README.md) has 12 scored tasks and one negative control across three projects.

```sh
uv run copperloop bench fetch
uv run copperloop bench verify --suite real
uv run copperloop bench run --suite real --strategy smallest
```

### v0.3 · Synthetic benchmark

The [synthetic suite](../src/copperloop/benchmark/cases.json) has 15 feasible cases and three negative controls across seven layouts. See [scoring and limitations](benchmark/README.md).

```sh
uv run copperloop bench list
uv run copperloop bench verify
uv run copperloop bench run --strategy density
```

## How the loop works

For the original pour workflow, preview rejects invalid or repeated plans and the host approves writes. The [experiment](../src/copperloop/experiment.py) keeps the last measured verdict. The [evaluation package](../src/copperloop/evaluation) handles paired tasks and replay.

![Original PCB, first attempt below the 90% target, and second attempt passing all five checks](report.png)

For the original single-board commands, the default is three graded attempts (`--max-attempts` accepts 1–4). A run
also has limits of 14 model requests, 12 tool calls and 40,000 reported tokens
across approval pauses. Model requests use a 60-second timeout. KiCad commands
time out after 60 seconds each.

### Evidence and scope

Each completed run under `runs/` has `result.json`, `trace.json`, a self-contained
HTML report and the last candidate as `after.kicad_pcb`, **including failed trials**.
Each `attempts/NN/` directory holds the proposal, approval, board, DRC and grade.
Active time covers the agent loop and grading, excluding human approval time.
Traces keep tool arguments and results. Prompts, private reasoning and credentials
are omitted. Review board metadata before sharing reports.

For `run` and `demo`, exit code **0** means pass, **1** means a measured failure and **2** means declined
approval, invalid input or execution error.

For `run --board path/to/file.kicad_pcb`, use a trusted, standalone two-layer PCB
with a single rectangular `gr_rect` outline on Edge.Cuts, a GND pad and no zones.
The only edit is one rectangular GND zone. Project settings, custom design rules
and schematics stay outside the workspace. Recheck the design in its original
project before fabrication.

</details>

### Live DeepSeek

**Optional paid calls.** Only use boards cleared for provider access. The provider receives the task, tool definitions, board metadata and results. Set `DEEPSEEK_API_KEY` or add `--dsh` for the local DeepSeek credential reader. Other model providers use their own credentials.

<details>
<summary>Billable provider examples and the original single-board measurements</summary>

```sh
uv run copperloop run --layer auto --min-coverage 90 \
  --prompt "Try the front first. Pour GND with a 1 mm inset and 0.3 mm clearance. Preserve the routing. If fill is below 90%, replan using the measured feedback."
```

- The default is `--model deepseek:deepseek-flash`. The opt-in `--dsh` reader uses
  `refs.DEEPSEEK_API_KEY` from `$DSH_HOME/.credentials.yaml` (default `~/.dsh`).
  It only works with the official DeepSeek provider and leaves dsh unchanged.
  Other Pydantic AI models such as `--model ollama:YOUR_MODEL` use their own credentials.
- Review each proposed edit in the terminal. For a hands-free run on the bundled
  fixture, pass `--approve-sample`. The CLI rejects combining it with `--board`.

### Three single-board checks from v0.2

Each row records one DeepSeek Flash run on the **same synthetic PCB** with KiCad
10.0.8. These examples show behavior under different constraints. They do not
estimate a model success rate. Click a case for its JSON evidence.

| Case | Target | Trial 1 | Trial 2 | Outcome |
| --- | ---: | --- | --- | --- |
| [Either side, prefer front](example-result.json) | 90% | F.Cu 81.67% | B.Cu 96.48% | Pass |
| [Front only, two clearances](clearance-result.json) | 80% | 0.65 mm 45.32% | 0.30 mm 81.67% | Pass |
| [Front only, fixed clearance](locked-result.json) | 90% | F.Cu 81.67% | No legal alternative | Fail |

**Both commands below call a live model and may incur charges.**

```sh
# Correct clearance while staying on the front
uv run copperloop run --layer F.Cu --clearance 0.65 --allow-clearance 0.3 --min-coverage 80

# Keep both the layer and the clearance fixed. Expect exit code 1
uv run copperloop run --layer F.Cu --min-coverage 90
```

</details>

### Develop

```sh
uv run ruff check
uv run ruff format --check
uv run pytest -q -rs
uv build --wheel
```

[CI](../.github/workflows/test.yml) checks the wheel and runs a physical smoke job. Tests use local stubs. [Single-board integration](../tests/test_end_to_end.py) needs KiCad 10 and [real-board repair](../tests/test_real.py) also needs the pinned cache.

Source available under [MIT + NO CLAUDE (MITNC-1.0)](../LICENSE).
See the [upstream license project](https://github.com/the-shop/mitnc) for the template.
