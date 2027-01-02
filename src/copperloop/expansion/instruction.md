# P01 · Power an accessory without disturbing the existing sensor

The working two-stage supply filter in project/ powers a sensor through J2. Fit a second connector J3 and its own series resistor R3 and reservoir capacitor C3. Preserve the original board, circuitry and connectors. Use interface.svg for a plan view. The complete coordinates, nets, catalogue, units and test vectors are in requirements.json. Submit only patch.json, once. The host compiles a linked KiCad schematic, board and BOM from the patch.

## Electrical and purchasing requirements

An ideal source drives VIN through the stated source resistance. Time zero follows DC settling. Both output loads are already connected at startup. Each event starts afresh. At zero, the supply changes linearly from start to level over 1 µs. Each current sink simultaneously ramps from zero to its stated value, drawing from its output to GND. A positive width_us initiates a 1 µs linear return to the initial state at that time. A zero width holds the changed values. Resistive loads remain fixed throughout. Short cases use a 1 Ω load from the start, with the supply at 5 V.

- J1 pins 1 and 2 supply VIN and GND. J2 pins 1 and 2 expose OUT and GND for the sensor. J3 pins 1 and 2 must expose B and GND for the accessory. Use existing nodes VIN, A or OUT as the tap for R3 pin 1. R3 pin 2 and C3 pin 1 connect to B. C3 pin 2 goes to GND.
- vout and vaux are the voltages of OUT and B relative to GND in V. isupply is the current delivered by the shared ideal supply in A. The load and sink fields are in Ω and A. Satisfy every inclusive interval at the specified time in µs at nominal values and every independent combination of all six passive tolerance endpoints. Components are ideal. Inductance, ESR and other parasitics are outside the model.
- Count all six passives plus J3 for cost per board and stock for the entire lot. J1 and J2 are supplied. The catalogue is hypothetical. Use exact labels.

## Mechanical and submission requirements

Use a JSON object of at most 32,768 UTF-8 bytes with exactly these four fields, without duplicate keys. The starter literal `{}` leaves the board unchanged. The three maps below use exactly R3 and C3 as keys. J3 is automatically fitted at the mandated position. Only added tracks go in the patch.

- netlist maps each reference to the ordered pair of net names for pins 1 and 2.
- bom maps each reference to its label from new_stock.
- place maps each reference to [x, y, direction]. Coordinates are integer grid counts relative to the top left at (90,80) mm, y down. One step is 1.27 mm. Pin 1 is at (x,y). Pin 2 is six steps right for H and six steps down for V. Keep pad centers at least two steps from the edge. For every pair of bodies including connectors, their spans between pin centers must be separated by at least three grid steps along x or y.
- tracks is a list of objects with exactly net, layer and points. Use only the selected tap, B and GND. Each path is on F.Cu or B.Cu with a list of at least two integer [x,y] points strictly inside the board. Use nonzero horizontal, vertical or 45° segments. The limits are 128 new segments and 80 mm of added copper. Use existing or new plated pads for layer changes. All pads have a 1.8 mm diameter and added traces are 0.4 mm wide. Leave no opens, shorts, dangling or retraced copper. The finished design must pass KiCad DRC, ERC and schematic parity checks. Original copper, components and rule settings must stay intact.
