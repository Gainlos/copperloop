# P01 · A second output on an operating board

[Original work order](../../../src/copperloop/expansion/instruction.md) · [Plan](PLAN.md) · [Calibration](CALIBRATION.md) · [Physical controls](controls/summary.json) · [First census](census/summary.json) · [Numerical review](NUMERICS.md) · [Reviewed census](census/refined/summary.json)

Add a connector, resistor and capacitor to the [working D05](../v17/README.md) board. Choose where to take power, place and route the addition, and keep the sensor within its original limits. A shared 4 Ω source impedance couples both ports. The participant sees the original project, a dimensional drawing, the full load cases and a hypothetical catalogue. KiCad builds the declared changes and checks the saved PCB against the original objects, manufacturing rules, schematic pins and BOM. ngspice tests both ports together. The independent check solves the linear network by modal decomposition.

| Selection criterion | Observation on the saved board |
|---|---|
| New port alone | The new operating limits pass. The existing sensor no longer meets its requirements. |
| Joint nominal margin | All nominal checks pass. At one corner the accessory reaches 3.957901 V at 4 ms, below 4.0 V. |
| Joint corner margin | A 1.1 kΩ and 1.5 µF branch from VIN passes. The sensor stays at or above 4.975576 V at the early check. |
| Alternate placement and values | A 1 kΩ and 1.2 µF solution also passes. |

The ten controls include an unchanged project, open track, alternate taps, a shortage and a fault-current case. Eight measurable submissions yielded 31,720 readings with no threshold conflicts. A separate [Harbor run](harbor-check.json) reproduced the negative and positive controls.

## What the census establishes

Use one fixed routing per tap on **one synthetic development board**. The 672 KiCad runs cover three taps, 16 resistors and 14 capacitors. Of the 624 available and affordable combinations, 31 passed at nominal values and 27 passed all declared conditions. Every passing design took power from VIN. Among the 292 available choices that meet the new port's ordinary operating limits, 214 fail the original sensor test. The 292 exclude neither startup nor fault failures from the count.

All 2,664,480 initial probes were recorded. One near-threshold reading caused a conflict. The first result remains 27 passes, 644 failures and one ungraded case. The secondary review re-simulated 185 readings on 124 designs at three step sizes. One original 4.200000 V measurement became 4.199999969679493 V, below the unchanged 4.2 V limit. That design already failed other checks. The reviewed count is **27 passes, 645 failures** with no unresolved numerical disagreement. The review is post hoc. It does not establish precision for arbitrary circuits.

## Reproduce

Use new folders. The control and reviewed census checks are offline. The ordinary census check deliberately returns a nonzero exit for its preserved conflict. The original run likewise returns a nonzero status on an unresolved measurement.

```sh
copperloop expansion check docs/evaluation/v23/controls
copperloop expansion check-refined docs/evaluation/v23/census/refined
copperloop expansion export P01 --out /tmp/extension
copperloop expansion grade P01 /tmp/extension/patch.json --out /tmp/grade
copperloop expansion controls --workers 2 --out /tmp/direct
copperloop expansion audit /tmp/direct --out /tmp/control-check
copperloop expansion census --workers 2 --out /tmp/catalogue
copperloop expansion audit /tmp/catalogue --census --out /tmp/primary
copperloop expansion refine /tmp/primary --out /tmp/refined
copperloop expansion check-refined /tmp/refined --source /tmp/primary
```

The final check reconstructs the original evidence, the set of selected probes, their time brackets and all acceptance decisions. It trusts recorded native output. The refinement invokes ngspice again, reusing the verified components. Only a fresh grade or census runs KiCad again. No production hardware or models were tested. P01 is separate from the locked collection.
