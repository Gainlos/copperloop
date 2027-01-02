# Instrument existing inputs without changing their function

Add high-impedance monitoring to the named input or inputs of the supplied editable KiCad project. Keep both assembly and electrical identities of the board intact outside the extension. Return a new editable project, an incremental BOM and a description of the added channels. Select components, find a suitable tap and plan each connection and location. There is no prescribed solution position.

## Development inputs

| Work order | Old contacts and load | Required order of new probes |
|---|---|---|
| CTL01-cc | J1 A5 and B5, 5.1 kΩ R1 and R2 returns | CC1 then CC2 |
| PWR10-cc | J1 A5 and B5, 5.1 kΩ R1 and R2 returns | CC1 then CC2 |
| CTL01-pull | U3 pin 23 / SW1 with 10 kΩ R6 | GPIO9 |
| PWR05-pull | J9 pin 3 / U2 pin 6 with 10 kΩ R9 | SCL |

These are independent change orders. Start each from its own original. Do not install two extensions together. Keep each dual input separate from the other, with only an ideal shared return in the electrical fixture.

## Electrical assumptions

Use a unit source and ideal high-impedance legacy logic. Simulate the two possible directions of each transition, starting at the other DC equilibrium. Evaluate both high and low, plus an externally disconnected instrument and a new pad shorted to ground at DC. Legacy resistance is ±5%. Added resistors vary independently by ±1%. Test 10 and 50 pF on the old line and both specified instrument capacitances. Use every combination of the endpoints. Open instrument leaves the added divider in circuit. Original high voltage is defined separately for each driver and old resistance, before extension.

| Test | Dual input | Single pull |
|---|---|---|
| Excitation | High through 10, 22 or 56 kΩ, low released through the existing return | High released through the pull-up, low driven through 20 or 80 Ω |
| Instrument | 2 or 10 MΩ, 10 or 50 pF | 1 or 4.7 MΩ, 10 or 40 pF |
| Probe high / original high | 0.66–0.85 | 0.50–0.72 |
| Probe low | ≤0.01 V | ≤0.01 V |
| High minus low | ≥0.05 V | ≥0.45 V |
| Original DC loss with load or open | ≤1% | ≤2.5% |
| Original DC loss with short | ≤3% | ≤5% |
| New port residual step error | ≤5% by 60 µs | ≤5% by 25 µs |

In both fixtures the old input must complete at least 90% of its transition by 1.25 times its original t90. At zero excitation check the impedance-based loss bound for a short. For the two-channel fixture, across both channels and all measured cases the spread of the high ratios must be at most 0.09. No protocol compliance, current capacity, hardware protection or device behavior is implied. The task verifies discrete ideal passive models.

## Allowed extension

A channel is one back-side cell. A series resistor connects the observed input to a new pad, a shunt resistor ties the pad to GND. The cell supplies two 0603 resistors and a bare circular 1.5 mm test pad. Choose values independently from 100, 120, 150, 180, 220, 270, 330, 390, 470, 560, 680, 820, 1000, 1200, 1500, 1800 and 2200 kΩ. The task specifies a mechanical interface and topology so the same intervention can be compared on different original layouts.

Submit a JSON object with exactly `job` and `channels`. Use the exact work order and one entry per required channel, in order. All coordinates use absolute millimetres within the board's rectangular bounds, with up to six decimal places. The generator writes `channels.json`, `monitor-bom.csv`, an append-only circuit drawing with labels and project-local symbols, the updated board and footprint libraries. It disallows extra unrelated changes.

| Channel field | Meaning |
|---|---|
| `series_k`, `shunt_k` | Integer resistor values in kΩ |
| `origin` | [x, y, angle] for pad 1 of the series resistor. Angle is 0, 90, 180 or 270 degrees |
| `sign` | 1 or −1 for the side of the second resistor |
| `tap` | [x, y] where the bottom-side signal lead starts |
| `via` | Boolean. Add a 0.6 mm outside, 0.3 mm drilled through via at the tap, or use existing signal copper |
| `stub` | Optional front connection from [x, y] to a new via. Use null if unused |
| `bends` | Zero to six intermediate [x, y] pairs on the back-side lead |

In local coordinates, resistor centres are (0.825, 0) and (0.825, 2 × sign). The pad centre is (3.9, sign). Apply each positive quarter turn as (x, y) → (y, −x). Lead and stub width is 0.2 mm. Limit combined external lead length to 40 mm times the number of channels. Keep original outline, traces, footprint placement, zones and rule settings. Ground fill can change after refill. Other plane fills must preserve topology and geometry within the declared numerical tolerance. Native ERC, saved-board DRC and schematic parity must introduce no new diagnostics.
