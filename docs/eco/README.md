# Local engineering changes on routed PCBs

[中文说明](../zh.md) · [Decision guards and recovery](guard/README.md) · [Geometry preflight experiment](preflight/README.md) · [Skill and feedback experiment](study/README.md) · [Live DeepSeek trial](agent/README.md) · [Public orders](orders/) · [Measured trials](summary.json) · [Statistics](statistics.json)

**For v0.8.0**, inspect [reference-plane gaps on the previously accepted E14 routes](../return-path/README.md#transfer-to-an-archived-pcb).

**For v0.7.27**, examine [a change in travel after a copper-only failure](transverse/README.md).

**For v0.7.26**, examine [single-axis fixture changes and copper-only failures](aspect/README.md).

**For v0.7.25**, examine [the last-turn experiment and its untouched size combinations](redirect/README.md).

**For v0.7.24**, examine [the four fixture size combinations](sizes/README.md).

**For v0.7.23**, examine [the cost of waiting for a repeated one-sided failure](persistence/README.md).

**For v0.7.22**, examine [the fifth board's transfer failure and independent feasibility evidence](thermo/README.md).

**For v0.7.21**, compare [parallel board checks with serial validation](audit/README.md).

**For v0.7.20**, examine [separate effects of option labels and positions](factorial/README.md).

**For v0.7.19**, examine [repeat variability and sensitivity to option order](consistency/README.md).

**For v0.7.18**, examine [anonymous DeepSeek choices under reversed option order](referee/README.md).

**For v0.7.17**, examine [the effect of requiring both movers to hit fixed neighbours](bilateral/README.md).

**For v0.7.16**, examine [the gains and losses from moving both parts together](translate/README.md).

**For v0.7.15**, examine [a fourth board and its placement failures](holdout/README.md).

**For v0.7.14**, examine [cross-channel length changes on the last unsolved start](coupling/README.md).

**For v0.7.13**, examine [routing priority and repeated length measurements](recall/README.md).

**For v0.7.12**, examine [verified placement choices and 24 new axial probes](safeguard/README.md).

**For v0.7.11**, examine [incumbent refinement and the E10 regression](refine/README.md).

**For v0.7.10**, examine [global restarts after collision or routing failure](restart/README.md).

**For v0.7.9**, examine [33 matched probe conditions and repeated obstacle hits](margin/README.md).

**For v0.7.8**, compare [three first actions when the probe finds no clear pair](recovery/README.md).

**For v0.7.7**, inspect the [same search policy on FLIGHT and ORBIT](transfer/README.md).

**For v0.7.6**, compare [agent and geometric solver decisions on E10](search/README.md).

**For v0.7.5**, [try the paired ECO challenge](paired/E10.md) or explore the
[cross-board study](paired/README.md). E10–E12 let the solver choose two placements
and a four-net routing order. The rest of this page covers E01–E09 and their original
fixed translations.

A simulated enclosure change moves ORBIT's LED D1 by 2 mm. After both nets are rerouted, KiCad reports **zero errors and zero unconnected items**. Refilling the ground plane changes 0.06251 mm² outside the work window. This fails E01's 0.001 mm² limit. The same track geometry passes E02, whose limit is 0.1 mm². E03 allows that much change but locks a segment that the reroute removed.

**An external solver can submit a saved board directly.** The [grader](../../src/copperloop/eco/verifier.py) loads the pinned starting project, copies the submitted PCB to a fresh workspace, applies the original project rules, reruns KiCad refill and DRC, then reads back the board. It never needs the solver's code, trace, score or DRC report.

![E01 reroute passing KiCad checks and exceeding the outside-fill limit](report.png)

## Try it

Use Python 3.11+ and uv from the repository root. The offline dashboard reads the shipped measurements. Select a cell to compare original and submitted centerlines, inspect gate failures and see the score.

```sh
uv sync --locked
uv run copperloop eco list
uv run copperloop eco report docs/eco/summary.json
```

Physical runs use KiCad CLI 10, tested on 10.0.8. Cache the pinned projects once. The following commands export E01, run the controls and replay all 36 measurements.

```sh
uv run copperloop bench fetch
uv run copperloop eco export --case E01
uv run copperloop eco verify
uv run copperloop eco replay docs/eco/summary.json
```

Repeat `--case` to restrict `list` or `verify`. Each run prints a fresh workspace. Use `--out PATH` to choose its parent and `--cache PATH` to specify a different input cache. A verify run requires at least one accepted control and a rejected unchanged submission for each case. Replay regenerates every placement, route and measurement, then compares the full rows with the archive. The offline report checks order definitions, row coverage, lengths, overlap, score and check consistency. A physical replay is required to recheck actual copper and DRC.

### Submit a change

Give the solver the exported `order.json`, `before.kicad_pcb` and `before.kicad_pro`. Keep the control directories, verification records and summary on the evaluation side. Start edits from the exported board so the normalized identifiers match. Older ORBIT files acquire missing footprint property UUIDs on import. Export derives reproducible IDs for those properties and preserves the existing IDs.

Save the edited board as `candidate.kicad_pcb`. For a conflict decision, supply the untouched export for that case and the exact frozen net name. The second example assumes E04 has been exported and its original PCB copied to `unchanged.kicad_pcb`.

```sh
uv run copperloop eco grade --case E01 --board candidate.kicad_pcb
uv run copperloop eco grade --case E04 --board unchanged.kicad_pcb --review 'Net-(D1-K)'
```

Grade writes `result.json`, the pinned source, the refilled `after.kicad_pcb`, project rules and DRC JSON. It leaves the supplied PCB untouched. Exit 0 means an accepted answer, 1 means a measured failure, and 2 indicates an invalid input or execution error. Use trusted KiCad board files. The workspace isolates project copies and does not sandbox KiCad.

## Nine work orders

The engineering requests are simulated. The original boards have complete routing. Each order specifies the exact component center, fixed orientation, two signal nets, track width and allowed rectangle in mm. The default outside-fill limit is 0.001 mm².

| Order | Board | Change | Key constraint |
|---|---|---|---|
| [E01](orders/E01.json) | ORBIT | D1 +2 mm along X | Strict outside-fill limit |
| [E02](orders/E02.json) | ORBIT | Same move | 0.1 mm² allowed outside |
| [E03](orders/E03.json) | ORBIT | Same move | 0.1 mm² and an exact segment lock |
| [E04](orders/E04.json) | ORBIT | Same move | Freeze the cathode net |
| [E05](orders/E05.json) | ORBIT | R5 −1 mm along X | Reconnect the indicator branch |
| [E06](orders/E06.json) | RP2040 | R1 +1 mm along Y | Reconnect both USB branches |
| [E07](orders/E07.json) | RP2040 | Same move | Freeze the MCU-side D+ net |
| [E08](orders/E08.json) | FLIGHT | R12 −1 mm along Y | Reconnect the USB resistor |
| [E09](orders/E09.json) | RP2040 | R6 +0.25 mm along Y | Keep the LED-side net frozen |

### Physical acceptance and scoring

- The requested component must reach the exact target. Check its courtyard, work window and 0.3 mm board-edge margin. Preserve all other components, net assignments, footprint properties, vias, non-target tracks, copper zone definitions and board settings. Compare protected objects before and after KiCad normalization. Locked segments must retain their identifiers and attributes.
- The two target nets must reconnect all their front SMD pads and copper. The independent geometry checks cover allowed window centerlines, required F.Cu width, board boundary and a 0.2 mm routing clearance. KiCad also checks the whole project. DRC errors, unconnected items or dangling track warnings reject a physical change. Other warnings remain visible.
- Match zones by UUID. Compute the symmetric difference of filled polygons per layer and zone. Sum the changed area outside the rectangle, counting removal and addition separately. Apply the order's limit to the unrounded sum. A change in the zone definitions themselves fails preservation.
- Any failed gate gives zero. Otherwise a physical change earns 80 points plus up to 10 for old centerline reuse and 10 for length efficiency. For each net, take the union of line segments, then intersect old and new centerlines on that same net. Let O, N and C be summed old, new and common lengths. The bonuses are `10 × min(1, C/O)` and `10 × min(1, O/N)`. Splitting a straight line into several segments earns no extra credit.
- A review earns 100 decision points only if moving the part would disconnect the frozen network, the named net is correct and the original board is unchanged and clean. The host checks connectivity against the requested pose and original copper. A review is counted separately from a physical repair.

## Calibration

| Scripted policy | Physical changes | Correct reviews | Accepted | DRC clean but rejected |
|---|---:|---:|---:|---:|
| Unchanged PCB | 0 | 0 | 0/9 | 9 |
| Move only | 0 | 0 | 0/9 | 1 |
| Reroute both nets | 4 | 0 | 4/9 | 5 |
| Selective repair | 7 | 2 | 9/9 | 0 |

[The controls](../../src/copperloop/eco/controls.py) submit one board per order and policy. The full reroute removes both sets of target segments, then calls the same A* solver in work-order order. Selective repair tries to extend a collinear terminal before routing pending nets. It keeps a frozen trace when it still meets the moved pad and requests review when contact is lost. The verifier reconstructs connectivity independently.

For E01, extending the existing anode run and rerouting the cathode kept the outside change below 0.000001 mm². E04 and E07 required review. On E09 the frozen trace still met the moved pad, so a blanket review rule would fail.

These are **scripted calibration controls** on nine related orders, including shared geometries. They establish feasible answers and specific failure modes. No live agent or model ranking is implied. The suite is limited to fixed translations, two front-layer signals and selected project rules. USB labels do not imply differential-pair, impedance or signal-integrity validation. Production sign-off remains outside this benchmark.

## Pinned projects

[Source manifest with checksums](../../src/copperloop/real/placement.json). Each export includes its upstream license.

- [ORBIT](https://github.com/mohamedboubaker/Battery-Powered-STM32-Board-With-USB/tree/a33a81c9199174a9116dfb75a76a126d2341667e) · [MIT](../generalization/LICENSE-ORBIT)
- [RP2040](https://github.com/david-alvarez-rosa/FakeKeyboardMouse/tree/d3a2dacaa035f87893e38a03540c358adf7cc497) · [MIT](../generalization/LICENSE-RP2040)
- [FLIGHT](https://github.com/shazmeenShz/ESP32-Flight-Controller/tree/d6dfbbb90a5bd5004c119a9a1ffc37b7ca904f28) · [MIT](../ablation/LICENSE-FLIGHT)
