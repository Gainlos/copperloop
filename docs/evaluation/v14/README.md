# Four real projects, four constrained receiver exercises

[Protocol](PLAN.md) · [Control results](controls/summary.json) · [Measured values](controls/measurements.json) · [View the source acceptance study](../v13/README.md)

**Scope.** Four public development projects from the pinned KiCad 10.0.8 examples. N01 is the same StickHub brief used in the prior validation. The remaining tasks exercise the additional source families admitted after checking escaped names against complete terminal sets. There are four unique project identities here. These results use deterministic controls only. No model was evaluated. No genuinely unseen project has been tested.

| ID | Project and boundary | Work order | Original | Local selection | Joint selection | Second solution |
|---|---|---|---|---|---|---|
| N01 | StickHub U1 pin 41 | Receiver loading, short pulse and release | Fail | Voltage | Pass | Pass |
| N03 | ColdFire U101 pin 2 | Abort input timing, including driven-low release | Fail | Voltage | Pass | Pass |
| N04 | PIC programmer J1 pins 3, 4, 7 | Three DC levels with a shared current budget | Fail | Current | Pass | Pass |
| N05 | Video P3, P2 and P1 pin 1 | Three DC levels, combined current and limited resistor variety | Fail | Current and variety | Pass | Pass |

For transient tasks, local selection means choosing a DC solution with few edits. Joint selection includes the four dynamic stimuli and all component tolerance endpoints. For DC tasks the local policy optimizes channels independently, while the joint policy applies the shared current and part-count limits. All controls deliver one set of edits. The same hidden part bindings feed the deterministic controls. These results check feasibility and grading, **not autonomous discovery of the wiring**. The participant-facing files contain the port identifiers and stock by circuit role.

Each DC task also includes isolated counterexamples for current and part variety. All four failed only their intended gate. The N04 independent selection equals its current-only counterexample. The 20 native trials cover **19 distinct designs**. All 6,672 measured observations agreed with the separate analytical implementation on gate outcomes and stayed inside the preset pointwise error limits. This includes repeated observations of the N04 design.

## Evidence limits and negative findings

- The [first ColdFire catalogue](rejected-N03.json) had 11 nominal solutions and zero all-corner solutions in 2,028 combinations. Keeping voltage, current, timing and component ranges fixed, the expanded E24 inventory yielded 181 nominal and five predicted robust designs out of 37,925. Two distinct positive controls were verified with native tools.
- A test caught an early export error that merged two resistor catalogues by part type. The participant contract now distinguishes series resistors, shunt resistors and shunt capacitors. Tests require the full list for each role to match the underlying admissible values.
- ColdFire and PIC have existing footprint-library warnings, and the video project has symbol-library warnings. [Pinned counts](../../../src/copperloop/receivers/sources.json) remain visible. Each run must preserve a fresh baseline signature over warning types, affected objects, sheets and positions. All require zero opens, zero DRC errors and no KiCad parity violations.
- Each bench uses ideal sources and prescribed loads in place of circuitry outside the selected network. Reverse-driving the specified resistor endpoints on the programmer and video board is a **hypothetical DC test**. Capacitors outside those resistive networks are open at DC. No claims about actual controller operation, switch mechanics, signal integrity, production sourcing or hardware safety follow from these tests.

## Reproduction

Run in the [pinned verifier container](../v12/README.md#work-locally) with its original, byte-identical KiCad demos. The matching source checkout from another release is not interchangeable. Keep all source projects and modified boards local. The participant submits only `changes.json`. The independent editor applies catalogue substitutions in the PCB and the correct schematic sheet, including the video project's child sheet. KiCad saves the board and exports its schematic XML. The evaluator checks the complete affected terminal sets, footprints, part values, unaffected board content and baseline issues. It constructs trusted ngspice inputs from the recovered devices.

```sh
copperloop receivers list
copperloop receivers export N05 --out /tmp/input
copperloop receivers grade N05 /tmp/input/changes.json --out /tmp/attempt
copperloop receivers controls --workers 2 --out /tmp/board-controls
copperloop receivers audit /tmp/board-controls --out /tmp/receiver-audit
```

The unmodified input returns 1. The local controls retain complete project copies. The archival audit trusts recorded ERC and DRC, recalculates protected board content, reloads the netlist, regenerates each SPICE deck, reparses each raw measurement log and compares with independent predictions. To recompute the compact numerical comparison without the original projects or engines, run the following command from the repository.

```sh
uv run --frozen copperloop receivers check docs/evaluation/v14/controls
```
