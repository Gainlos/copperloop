# Two-port design from a blank board

[Design contract](PLAN.md) · [Participant instructions](../../../src/copperloop/design/instruction.md) · [Control grades](controls/summary.json) · [Physical observations](controls/measurements.json) · [Stress extension](../v17/README.md)

A participant receives a brief, stock list, loads, measurements, a 55.88 × 33.02 mm outline and two fixed connectors. It defines up to five passives, circuit connections, placement and tracks on a 1.27 mm grid. The grader makes private KiCad symbols and footprints, creates a linked schematic, PCB and BOM, runs ERC, exports XML and runs DRC with parity, refill and save. It reads the saved PCB and checks every pad, part, net, track, placement, cost and lot count before interpreting the signal path. Only trusted components read back from the resultant layout can enter the simulator. No arbitrary SPICE deck or executable input is accepted.

### What changes with the topology constraint removed?

The four electrical briefs are paired with [F01–F04](../v12/ELECTRICAL.md). Only D01 passed with the optimized static-divider baseline. The blank board and fixed 10 kΩ link passed none. All four admitted at least two distinct graphs.

| Requirement | Primary graph | Alternate graph | Worst normalized margins, primary / alternate |
|---|---|---|---|
| D01 · Two ADC loads | 10 kΩ series, 5.1 kΩ shunt | Split series arm, 6.8 kΩ + 3.3 kΩ | 0.223 / 0.257 |
| D02 · Enable glitch | 4.7 kΩ, 220 nF low pass | 220 Ω, 4.7 µF, 10 kΩ output isolation | 0.105 / 0.171 |
| D03 · Bipolar edges | 56 nF, 4.7 kΩ high pass | Additional 100 Ω output isolation | 0.194 / 0.188 |
| D04 · Sag and load recovery | 470 Ω, 4.7 µF low pass | Split series arm, 330 Ω + 220 Ω | 0.201 / 0.224 |

The original four-part D04 fixture can be simplified without violating any public check. This is a valid result. A structurally different circuit can still have a similar transfer function, particularly a split resistor. The control solver considers a bounded family of ladders and prefers small feasible designs. It uses a fixed column layout. Its success on four known requirements does not demonstrate autonomous schematic drafting, dense placement, general routing or model performance.

The raw run contains 20 matched controls and five intentional faults. Disconnected and shorted tracks failed DRC. A placement collision passed copper DRC but failed mechanical clearance. One unknown stock label was rejected before native compilation. Three identical capacitors worked electrically but left a shortage of 50 for the specified lot. An independent nodal solver agreed with ngspice at all 530 measured points. Distances to interval edges are divided by each interval's full width. Physical failures lack electrical measurements.

### Run locally

```sh
copperloop design export D04 --out /tmp/participant
copperloop design grade D04 /tmp/participant/design.json --out /tmp/private-grade
copperloop design controls --workers 2 --out /tmp/design-controls
copperloop design audit /tmp/design-controls --out /tmp/design-audit
copperloop design check docs/evaluation/v16/controls
```

The freshly exported design is blank and should fail. Work in a fresh output location. Only grading and controls need the [native image](../../../Dockerfile.kicad). Audit reconstructs native results from the stored PCB, XML, ERC, DRC, simulator input and logs. Check reruns the deterministic selection, validates the compact data and recalculates the numerical comparison offline. It trusts the archived physical observations.

### Verifier reproducibility

The [first native run](controls-first/summary.json) passed locally. Separate verifier trials had identical scores but different saved PCB hashes. Repeating the same compilation revealed that KiCad synthesized random UUIDs for the missing Description and Datasheet properties. The compiler now assigns them deterministic IDs. All 25 controls were rerun. The prior outcomes and all 530 measurements were preserved. The [second transport comparison](harbor-check.json) covers eight submissions of blank designs or unchanged receiver projects and eight known-good submissions. All 16 Harbor trials matched direct grades across 2,401 samples. The comparison includes the exact saved board hash for D01–D04.

Export with `copperloop harbor design D04 --out /tmp/design-d04` or `copperloop harbor receivers N04 --out /tmp/receivers-n04`. The latter needs the installed example tree. [Harbor instructions](../v13/README.md) describe the private controls. Compare all four designs and all four receiver projects with `python ci/check_functional_harbor.py JOBS --design DESIGN_CONTROLS --receivers RECEIVER_CONTROLS --out RESULTS.json`. Preserve original boards locally and keep the oracle outside participant workspaces.
