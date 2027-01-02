# Functional addition to an existing KiCad design

## Scope

The open design benchmark permits changes on an empty, simple outline. Existing-project tasks only replace passives. This study requests two new components, a net and copper attached to existing terminals. Evaluate three already inspected example projects, PIC programmer, ColdFire and video. They are development data. No commercial files or unpublished boards are used. The selected sources have no filled zone on F.Cu, allowing an unusually strict preservation test.

## Protocol before native calibration

- Add one front-mounted series resistor and one polarized indicator on a specified power rail, retaining all original footprints, positions, tracks, vias, net connections, board rules, outline and zones. Use a small synthetic catalogue. The participant selects parts, locations and a front copper path to existing supply and return terminals. Keep existing devices and copper read-only. Check schematic and physical pin maps against the exact intended extension. The indicator branch is a hypothetical test load. The original active electronics are outside this bench.
- Compare fresh KiCad ERC, XML and DRC with refill, save and parity against the same original project in the same environment. Reject new warnings, changed protected objects and mismatched pins. Keep all user input declarative and bounded. Generate only trusted host library assets. Record any baseline problems. Use placement occupancy as a conservative 2D screen with explicit limitations.
- Measure forward current at rail variations, off behavior, resistor dissipation and a shorted-indicator fault with ngspice. Compare with an independent device equation using the same explicit idealized parameters. Measure both LED current and terminal polarity. Never treat a passing local test as hardware certification.
- Run unchanged, naive and stronger deterministic controls on identical public briefs and equal submission budgets. Require a native passing witness, a failing starter and an alternate implementation before admitting each project. Probe opens, wrong polarity, altered original nets, schematic mismatch, field injection, marginal current and isolated sourcing failures. Preserve infeasible and runtime outcomes. The partial nonlinear model, repeated perturbations and the original projects are separate experimental units. No live model runs.
