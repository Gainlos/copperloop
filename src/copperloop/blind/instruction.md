# Deliver an original three-port KiCad design

Read requirements.json. Choose all non-connector parts, topology, placement and
tracks. Edit design.json. Run `python3 cad.py design.json delivery` with Python
3.11+ and submit the resulting directory once. It must contain exactly
design.json, submission.kicad_sch, submission.kicad_pcb and bom.csv. The writer
supplies symbols, footprints and deterministic file syntax. It does no design
search, wiring or checking of electrical performance. Rebuild into a fresh
directory after each edit. Do not resave exported files in the GUI.

## Electrical requirements

Use small-signal AC magnitude in volts. VIN is an ideal signed real phasor
`vin`. OUT has `load` ohms to ground. In mix, A is a second ideal signed
voltage `aux`. In split and bridge, A has `aux` ohms to ground. All other
load and source impedances are absent. For each case at `hz`, out and a
refer to the magnitudes of OUT and A. diff means |OUT − A| computed on
complex voltages. Meet every inclusive interval at nominal and all independent
extremes of the listed tolerances. No approval by matching a reference design.
Use 2–5 R/C stock items with enough inventory for the whole lot under the
per-board price limit. All three preinstalled connectors cost zero.

## Design schema

* netlist maps R1..R99 or C1..C99 to two different nets in pin order, chosen
  from VIN, OUT, A, GND and optional internal B. Use the same references in
  netlist, bom and place. Exclude J1, J2 and J3 from all three. Each net in use
  needs at least two pins. All signal ports and B if used must be joined through
  parts without using GND as a link.
* bom maps each reference to an exact matching stock label. place maps it to
  [x, y, orientation] for pin 1. Integer grid, 1.27 mm per step, x right, y
  down. H puts pin 2 six steps right, V six down. Fixed ports use the same
  convention. Board is 44 by 26 steps. Keep pad centers at least 2 steps
  from the outline. Any two pin-to-pin body spans including connectors must
  have a gap of at least 3 steps in x or y.
* tracks is a list of {"net":"VIN","layer":"F.Cu","points":[[3,8],[6,8]]}
  style objects. Wire all pads including ground. Up to 128 nonzero horizontal,
  vertical or 45-degree segments strictly inside the board. Use F.Cu and/or
  B.Cu, only change layer at a plated pad. Pads are round 1.8 mm, holes
  0.9 mm, tracks 0.4 mm. Avoid opens, shorts, repeated copper and dangling
  ends. All ERC, DRC and schematic parity checks must be clean. Limit
  design.json to 32768 bytes with unique keys, no extra fields.
