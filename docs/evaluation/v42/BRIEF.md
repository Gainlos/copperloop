# Add a PWM monitor port

A technician needs a low-noise, probe-accessible representation of the duty cycle on the LED control input. Add a passive output on a front-side circular test pad. It is for the specified high impedance instrument only. The original control function must keep working, even if the new measurement port is shorted to ground. Keep the original board outline, copper, footprints, schematic and rules intact. Ground-zone fills may change after native refilling.

## Design freedom

Read the provided SNS07 development project to locate the input and return and understand the existing control divider. Submit your own electrical connections, component choices, locations, orientations and copper paths. The host appends a labeled circuit to the schematic and instantiates the supplied footprints on the board. The solution must include a saved editable KiCad project plus a matching incremental BOM. Use the canonical design format to generate this package. Only additions expressible in this format are accepted. There is no requirement to match a reference geometry or topology.

- The UTF-8 JSON object contains only `parts` and `tracks`. One to five passive parts plus a bare test pad. Each part has exactly `ref`, `value`, `nets`, `x`, `y` and `angle`. Two-terminal nets are in pad order. Use distinct references R101–R105 or C101–C105. TP101 must have value MON and a single /MON connection.
- The only external nets are /LED_PWM and GND. Output is /MON. Optional local nodes /T1 through /T4. Every internal node needs at least two pins. Choose 0603 resistors from 10k, 15k, 22k, 27k, 33k, 39k, 47k, 56k, 68k, 82k, 100k, 150k, 220k, 330k, 470k, 680k or 1M. Choose 0805 capacitors from 1n, 10n, 22n, 47n, 68n, 82n, 100n, 120n, 150n, 180n, 220n, 330n, 470n or 1u. These are engineering values with test assumptions, without procurement claims.
- Front-side placement centres and track points use absolute millimetres, at most six decimal places, x in [100.4,149.6] and y in [100.4,133.6]. KiCad orientation is 0, 90, 180 or 270 degrees. Each track has `net`, `layer` (F.Cu or B.Cu), `width` (0.20, 0.25, 0.30 or 0.40 mm) and `points` (at least two [x,y] pairs). No new vias. At most 50 nonzero line segments totalling at most 65 mm.
- Meet KiCad 10.0.8 ERC, DRC, schematic parity, component and net connectivity checks with no new exclusions. The grader resolves symbols and footprints against a frozen library reconstructed solely from the pristine source. Any violation in this normalized environment prevents acceptance. Do not edit a table or provide your own libraries.

## Electrical envelope

The driver uses a 0 to 3.3 V step and a separate 20 kHz, 50% duty square wave. Check the original CTRL output with its 1 MΩ load and the new MON port. Measure t95 settling after the step and steady peak-to-peak PWM ripple. For the short test hold the driver high and short MON to ground.

| Gate | Existing CTRL | New MON |
|---|---|---|
| DC gain relative to raw driver | 0.190–0.205 | 0.82–1.00 |
| Settle to within 5% | ≤35 ms | ≤22 ms |
| Periodic ripple | ≤1.3 mVpp | ≤12 mVpp |
| Step voltage | — | −0.05 to 3.35 V |
| MON short to ground | DC gain 0.190–0.205 | absolute current ≤0.12 mA |

Pass all nine discrete conditions. Use the product of driver resistance {0,100 Ω}, MON load {1,10 MΩ} and simultaneous new-component factors {(R × 0.99, C × 0.8), (R × 1.01, C × 1.2)}. Also check nominal new parts at 100 Ω and 1 MΩ. The original passive components remain at nominal. This tests local behavior, without evaluating the entire product, optical path, embedded software or production suitability.
