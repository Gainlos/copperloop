# Cross-board monitor calibration

The four deterministic submissions pass two fresh native checks each. Three public development boards support four work orders. Two orders use the same board. There were no model calls, independent holdouts or production decisions. The [work order](../v45/BRIEF.md) prescribes a two-resistor unit and the contact names. The search chooses resistance pairs and physical realizations. A second assignment at the same coordinates tests freedom to select component values.

| Order | Source | kΩ, series / shunt | External signal lead (mm) | New vias | Layout attempts charged |
|---|---|---:|---:|---:|---:|
| CTL01-cc | [ESP32-C3 minimal, CERN-OHL-P-2.0](https://github.com/Josedg45/esp32-c3-minimal-board/tree/ec15bb5796ee1dcb995fb23f2704d69947fa6d4e) | 220 / 1200 × 2 | 9.549 | 2 | 30,798 |
| PWR10-cc | [LMB distro, CERN-OHL-W-2.0](https://github.com/erikbuild/lmb-distro-board/tree/3982cf2a60ee0099d491edc282c965f129fb9cea) | 220 / 1200 × 2 | 4.673 | 2 | 318 |
| CTL01-pull | same ESP32-C3 | 270 / 560 | 1.250 | 1 | 6,771 |
| PWR05-pull | [SNAP power controller, CERN-OHL-P-2.0](https://github.com/jaisor/SNAP_Power_Controller/tree/271456a8f8d27bff45cd065966ec7699299ea9f1) | 270 / 560 | 10.714 | 0 | 26,569 |

The search checks 289 resistance pairs per fixture and charges at most 131,072 placement units. It receives no final score. It can read the whole board and uses development-specific assumptions about the ground fill and available board surfaces. Both dual installations use the same component values. So do both single installations. The results establish transfer of a limited operation across known layouts. They do not measure topology discovery, new product design or MCP perception.

## What changed on replay

- [First protocol](../v45/README.md) withheld all 19 native records. New hidden field IDs were unstable.
- [Second protocol](../v46/README.md) retained exact saved board hashes. Two disconnected controls still had different diagnostic evidence. Its single-contact exception did not address those cases.
- [Contact protocol](PLAN.md) reran all 27 submissions twice. In this pair 20/23 controls match byte for byte. The three additional confirmations use exact geometry and alternative incident items at the original cuts. The [summary](summary.json) records the protocol hash, both witness orders and the strict comparison separately from the contact-level verdict. The two measurement files differ. All 19 saved PCB hashes and all four participant records agree exactly. All 23 controls meet their individual expectations.

The eight good designs include four alternate resistance assignments. Eight submissions fail delivery checks. Five have a physical fault, including four opens and one DRC-clean proposal that removes about 0.090052 mm² of an existing VBUS plane. Five have an electrical failure. One otherwise viable candidate lacks ngspice and stays unresolved. That unresolved verdict is expected in this outage test.

Every native run uses independent KiCad 10.0.8 ERC, netlist export, schematic parity and DRC with refill and save. It permits only the unchanged preexisting diagnostics. Protected non-ground planes retain topology and meet symmetric difference and boundary thresholds. Return-current paths through changed ground pours are outside the test. An independent analysis uses the saved assignments, with 480 conditions per dual-input channel or 320 for a single pull. ngspice 44.2 checks selected terminal readings at analytical extrema. It does not search for missed extrema. Neither analysis certifies USB-C, I²C or the complete physical board.

## Replay

From the repository root, check the retained evidence or render an offline report without the upstream project files.

```sh
copperloop transfer incident docs/evaluation/v45
copperloop transfer interim docs/evaluation/v46
A=docs/evaluation/v47
copperloop transfer check "$A"
copperloop transfer report "$A" --out runs/transfer.html
```

Use a new directory for each output. The next commands first validate three local inputs from the [intake](../v39/README.md). To retrieve missing originals explicitly, add `--download` to `sources`. Keep original license files with the generated project. The source projects and working copies are not included here. Set `IMAGE` to a local Linux amd64 CopperLoop image with the versions above. Only the exact recorded image digest qualifies for the paired comparison.

```sh
copperloop transfer sources "$A"
copperloop transfer solve "$A" PWR10-cc --out runs/search
copperloop transfer export "$A" PWR10-cc runs/search/channels.json --out runs/design
copperloop transfer verify "$A" PWR10-cc runs/design --image "$IMAGE" --out runs/grade
copperloop transfer screen "$A" --image "$IMAGE" --out runs/left
copperloop transfer screen "$A" --image "$IMAGE" --out runs/right
copperloop transfer compare "$A" runs/left runs/right
```

A comparison validates the precommitted measurement format and recomputes decisions. It cannot establish independent execution by inspecting two copied files. The local acceptance test also requires exact reconstruction by the declared compiler, which excludes other writers. [Next experiments](../ITERATION.md) separate engineering validity from this format restriction.
