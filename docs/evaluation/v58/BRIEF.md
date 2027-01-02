# Monitor two slow logic signals with one analog input

Extend the supplied synthetic KiCad 10 carrier without removing J1 or changing the 100 kΩ legacy pull-downs. Two external push-pull sources drive A and B. Expose a passive, low-bandwidth measurement at a single test pad P. Decode the input pairs 00, 01, 10 and 11 in that order, with A the most significant bit. Supply a populated incremental BOM, editable schematic, PCB, local symbol and footprint libraries, plus three fixed thresholds in decoder.json. Deliver separate editable copies for each required assembly.

## Available parts and installation

Use three 1% 0603 resistors, one 5% 0603 capacitor and one unpopulated 1.5 mm test land. The resistance grid consists of E12 values from 10 to 2200 kΩ inclusive. Capacitance choices are 100, 150, 220, 330 and 470 pF. R3 and R4 connect A and B respectively to the mixing point.

* In the shunt circuit the mixing point is P. R5 runs from P to ground.
* In the isolated circuit the mixing point M connects through R5 to P.

C1 always joins P to ground. TP1 is P. There are ten keyed insert locations, all on the back. Location i has its TP1 centre at (115 + 2.5 i, 109) mm, for i from 1 to 10. Keep all original features, except the ground fill may change when refilled. New signals have 0.2 mm width. The host supplies the rigid land pattern and lead template. Its use is part of the controlled task. Do not modify copper to create an artificial delay.

Station i adds i pF in the normal A assembly. The B assembly adds 40 + i pF. This is a stipulated instrument port load, including a longer fixture in B. It is independent of the ADC and selected capacitor. Site cost is i. There is no electromagnetic extraction. The shared order requires the same topology, resistor values, capacitor and fixed thresholds for both assemblies. Only positions may differ.

## Electrical contract

Voltages below are fractions of a shared supply and ADC reference. The supply is 3.3 V ±5%. Each source alternates between the rails through an independent 80–320 Ω output resistance. The legacy pull-downs are 100 kΩ ±5%. Values vary independently but remain identical before and after each transition of one physical unit. Let all states start at equilibrium.

| Order | ADC resistance, MΩ | ADC capacitance, pF | Allowed steady 11 | DC clamp current limit | Assemblies |
|---|---:|---:|---:|---:|---|
| balanced | 1–4.7 | 10–40 | 0.84–0.988 | 55 µA | A |
| headroom | 4.7–10 | 20–50 | 0.84–0.95 | 55 µA | A |
| fault | 1–4.7 | 10–40 | 0.90–0.99 | 40 µA | A |
| shared | 1–4.7 | 10–40 | 0.84–0.988 | 55 µA | A and B |
| conflict | 1–4.7 | 10–40 | 0.90–0.99 | 26 µA | A |

1. Each state expands by 0.005 for ADC error and 0.002 for settling residual on both sides. The smallest gap between adjacent expanded bands must be at least 0.225. Each fixed threshold must lie at least 0.1125 from the two neighbouring expanded intervals. Assume no per-unit calibration.
2. Neither legacy input may move by more than 0.0045 of supply due to the new load. For the fault test, disconnect the ADC and clamp P to either rail. Bound the current entering the added network at DC in all four states.
3. After any transition the error at 95 µs must be at most 0.002 of supply. A single 1.8 µs pulse may shift P by at most 0.18. Storage is confined to P. The A and B pins have no additional capacitors. These are linear, one-pole fixture tests.
4. If the constraints are incompatible, decline the order. A failed search alone does not prove that no design exists.

Manufacturing, terminal protection, thermal effects, sampled ADC loading, noise spectra and hardware performance are outside these assumptions. Never connect these development drawings directly to hardware on the strength of this exercise.
