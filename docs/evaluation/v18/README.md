# W01 · A clean analog board can still generate false button presses

[Work order](../../../src/copperloop/firmware/instruction.md) · [Predeclared plan](PLAN.md) · [Compiled controls and sources](../../../src/copperloop/firmware/controls) · [Results](controls/summary.json) · [Harbor control](harbor-check.json)

The task combines a [blank-board D02 front end](../v16/README.md) and a small RV32I controller. Participants supply both the circuit and a stateful sampled function. After native verification the harness derives the devices from the KiCad-saved board, runs separate ngspice transients, converts voltages into ADC codes and interprets the function at each sample. The low bit of the returned state drives a digital output. Correct outputs must follow valid input edges within 1.0–2.6 ms and produce no other transitions.

## Compare the same input under four controllers

| Compiled function | Failed conditions, two parts | Failed conditions, three parts | Mechanism |
|---|---:|---:|---|
| Constant low | 60 / 80 | 108 / 144 | Ignores all genuine presses |
| Single threshold | 80 / 80 | 144 / 144 | Responds early or toggles on disturbances |
| Hysteresis | 21 / 80 | 32 / 144 | The 1.25 ms disturbance can cross both thresholds |
| Three consecutive samples | 0 / 80 | 0 / 144 | Requires sustained readings before changing state |

Only the last controller satisfies all conditions. Its smallest valid transition margins are 425 and 300 µs, respectively. The experimental unit is **one development work order**. Each design is exposed to four pulse trains, two resistive loads, two sampling phases and its own nominal and extreme tolerance cases. There are 224 distinct paired conditions, 17,920 sampled voltages and 71,680 controlled function calls. Do not treat those counts as independent boards. These are deterministic comparisons. No model participated.

All ADC results agreed with a separate superposition calculation. The maximum voltage difference was below 1.2 µV. Every returned state was also checked against a scalar implementation. The four additional negative trials include a blank, an electrically failing board, an unsupported word and an infinite loop terminated at the per-sample budget. The final digital verdict uses exact ordered edge windows. An alignment step labels omitted, additional, early and late transitions for explanation only.

## Inspect and reproduce

```sh
uv run --frozen copperloop firmware check docs/evaluation/v18/controls
uv run --frozen copperloop firmware report docs/evaluation/v18/controls --out runs/controller.html
```

The self-contained HTML view compares the same analog input with four digital outputs. Use the cursor or keyboard slider to inspect sampled voltage, ADC code, output, returned state and instruction count. Changing the front end resets the tolerance field to nominal. Check and report trust archived measurements, replay the instructions, recompute ADC conversions and assess the independent numerical model. A new physical run uses the [native image](../../../Dockerfile.kicad).

```sh
copperloop firmware export W01 --out /tmp/participant
copperloop firmware grade W01 /tmp/participant --out /tmp/grade
copperloop firmware controls --workers 2 --out /tmp/w01
copperloop firmware audit /tmp/w01 --out /tmp/w01-audit
copperloop harbor firmware W01 --out /tmp/harbor-firmware-w01
```

Use new destinations. The starter intentionally fails. The native audit checks submitted bytes, artifact hashes, ERC, DRC, exported netlists, sampled time grids, controller ticks and replayed transitions. The Harbor comparison uses the private blank and known-good controls described in the [transport protocol](../v13/README.md). Run `python ci/check_functional_harbor.py JOBS --firmware /tmp/w01 --out RESULTS.json`. The separate verifier reproduced both outcomes and the passing trace digest for 6,400 controller calls.

### Scope of the firmware result

The four C controls were compiled offline with LLVM 23.1.5 for RV32I. The text sections contain no unresolved relocations. To compare a trusted checkout against the recorded bytes, put the matching clang, llvm-objdump and llvm-objcopy on PATH and run `bash ci/check_controller_build.sh`. Compiler versions can emit different instruction sequences. Grading consumes hexadecimal bytes only. Participant source is never built or run on the host. The supported subset has integer registers, local branches and a fixed return convention. It models neither processor timing nor interrupt handling. The ADC, source and loads are ideal. There is no feedback from the controller output into the analog plant. This is a co-verification experiment on a small interface, without a complete microcontroller, product firmware or manufactured hardware.
