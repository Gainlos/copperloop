# Real-board component audit · stage 1

Freeze this protocol before looking at component populations. Reuse the existing v12 source screen as public development data. No holdout claims. A separate task family keeps the native signal-repair eligibility and the 0/20 result intact.

## Question

Can the evaluator recover real passive networks from unmodified boards with matching schematics and independently test a controlled local engineering requirement, beyond the four authored circuits? Preserve the distinction between a real netlist and an invented stimulus.

## Source and inclusion

- Primary source is the official pinned KiCad 10.0.8 image's `/usr/share/kicad/demos` directory. Secondary audit uses the source revision in [v12](../v12/ADMISSION.md). Treat duplicate families as one. Select only the prior screen's **zero-error and zero-open** boards. Keep skipped rows in the denominator.
- Copy full project directories locally to retain schematic child sheets, local libraries and rules. Refuse symlinks, path escapes, changed bytes, or missing matching schematic and project. Source assets must stay local. No network, remote agents or redistribution.
- Rerun KiCad 10.0.8 ERC, PCB DRC with schematic parity and save/refill, plus XML netlist export. Keep baseline warnings, exclusions and failures visible. Track any changes to warnings separately. Do not use source projects with unresolved opens, design errors or different pins to claim a verified submission.
- Enumerate two-terminal passives as ordinary R/C designators with two named, distinct physical terminal nets. Require an exact schematic reference, value and pin pair. Ignore networks with unrecognized units. Count potential divider, series-R/shunt-C and pull-up motifs separately. Pin pairs alone do not establish the behavior of a powered product.
- Do not select a board by policy scores. Require independent native controls, documented fixture boundary conditions and an intentionally failing start before any new task is admitted. A slice with ideal bench loads measures only that local model. No whole-board, firmware or manufacturing claims.
