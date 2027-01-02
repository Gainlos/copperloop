Design a passive two-port for the electrical tests in `requirements.json`. Submit only `design.json`. The host builds a KiCad schematic, parts list and PCB from it. Every design rule, procurement condition and electrical measurement must pass.

## Electrical tests

J1 connects VIN to a voltage source referenced to GND. J2 connects OUT to a load resistor to GND. The fixed connectors are already fitted. You choose every other connection and part. A and B are optional internal nets. All used nets must have at least two pins. Connect VIN to OUT via parts without relying on GND as a signal path. Each internal node must have a DC path through resistors to VIN, GND or OUT. There must be no floating subcircuits.

VIN starts at dc volts. At zero it ramps to level in 1 µs. A nonzero width_us starts a 1 µs return ramp at that time. The OUT load is exactly load_ohm. An extra OUT-to-GND current sink pulses from zero to sink_a with the same timing. Each check is an inclusive interval at us microseconds relative to the stimulus start. vout is measured in volts and isupply is current delivered by VIN in amperes. Satisfy all checks at nominal values and every combination of independent tolerance endpoints. Capacitors are nonpolar. Components, sources and probes are ideal.

## Design file

Use one JSON object with exactly the four fields in the starter file. No duplicate keys. Use the same set of one to five component references in the first three maps. Reference names are R or C followed by a number from 1 to 99 without leading zeroes. Do not include the fixed ports in these maps.

- **netlist** maps each reference to its two different pin nets in pin order.
- **bom** maps each reference to one exact stock label of the matching type. The catalogue uses ohms and farads. Check the unit cost cap in cents and total stock for the entire lot, excluding the connectors.
- **place** maps a reference to an array of three entries, pin 1 x, pin 1 y and orientation. H places pin 2 six grid steps to the right. V places it six steps down. Integer coordinates start at the top left of the board. Check both pads against the edge limit. For each pair of bodies, including connectors, project their pin-to-pin spans onto both axes. At least one axis must separate the spans by three grid steps or more.
- **tracks** is a list of objects, each containing net, layer and points. A point is an integer pair of x and y. Each path has two or more points strictly within the outline. Use nonzero horizontal, vertical or 45° segments. Each net must be fully connected, including the common return. Both layers are available. Change layers only at a plated pad. Tracks are 0.4 mm wide and pads are round with diameter 1.8 mm. There are no hidden routes or planes. Do not leave dangling, duplicate or shorted copper.

The board dimensions, pitch, locations and clearances in the JSON file are grid counts. One grid step is 1.27 mm. Only the trusted KiCad project is graded. Do not send scripts, sidecar files or simulator commands.
