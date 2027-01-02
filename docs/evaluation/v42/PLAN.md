# Open circuit extension · development calibration

Use only the public SNS07 development board from [the second intake](../v39/README.md) and its unchanged project files. Read the [participant brief](BRIEF.md). Grade the actual saved files in independent containers, without relying on a self-reported simulation, route or task status. No model calls. All labels are development controls. During development, both solutions and selected faults were inspected to establish feasibility. The original-load fault first hit mechanical DRC, and was relocated before closing this roster to isolate its electrical effect. Calibration cannot establish accuracy on unseen projects.

## Intended controls

| Submitted change | Expected observation |
|---|---|
| Series resistor and shunt capacitor | Pass all nine fixture cases |
| Resistive divider and shunt capacitor | Pass the same cases with a different topology |
| Unedited board or scalar-only update | No port delivered |
| Inconsistent BOM, changed project settings or untracked old value | Scope rejected before opening the supplied project |
| Missing output segment | Native unconnected items |
| Output copper shorting a grounded pad | Native short |
| Small capacitor | Excess output ripple |
| Large capacitor | Slow output settling |
| Single-condition trap | Nominal case acceptable but at least one non-nominal ripple failure |
| Lower resistance with more capacitance | Excess current during a short |
| Additional parallel loads | Original output fails its gain requirement. Several new-port gates may also fail |
| Missing ngspice after a verified physical pass | Unresolved, without a circuit failure |
| Fixed-budget reference search | Report the observed result, including failure or abstention. No expected label |

The two witnesses are constructed solutions. The unedited board is the weak baseline. A separately implemented, deterministic public solver attempts a single design with 256 search units. An R domain, a nine-condition estimate for an RC pair or a complete placement attempt each cost one unit. The solver has access to the work order and original board. It cannot use the private test observations, native grader or controls. The outcome does not measure independent agent reasoning. No results are pooled across different tasks or product samples.

## Verification protocol

For each batch check all original fixed file hashes, emit a complete new set of proposals and record every case. Scope is constrained to the canonical generator output. Require an exact match to the explicit submitted change set, all original bytes except the permitted appended blocks, and a matching incremental BOM. Then check the normalized originals and every accepted proposal with KiCad 10.0.8 in isolated non-root, read-only, networkless Docker containers. Build the symbol and footprint lookups from the pristine original only, with the two upstream document hashes enforced. These verify consistency with the original, without claiming consistency with manufacturer or upstream KiCad distributions. Preserve the difference between the [unaltered v39 environment](../v39/measurements-1.json) and this controlled library environment.

Run ERC, netlist export, DRC with refill and save, schematic parity, full original object and copper checks, exact added part and trace readback, and BOM agreement. Only a physically confirmed project can reach ngspice. Read the measured circuit from actual pads and nets, verify the original branch, measure DC, short, startup and PWM independently. Count engine errors, unmeasurable outcomes, measured failures and missing design attempts separately. Never grant a pass with any incomplete gate. A measured failing requirement remains a failure even if another metric was unmeasurable. Include explicit per-gate evidence.

Run the complete roster twice with the same image digest, fresh containers and independent working directories. Require exact agreement on results, commitments and raw observations. Keep discrepancies unresolved rather than selecting a better pass. Report the two topology controls, accepted and rejected cases, the outage, and the autonomous search baseline separately. The development harness tests a local passive extension. There is no evidence about analog active stages, medical use, full-device safety, untested tolerance combinations, procurement or manufacturing.
