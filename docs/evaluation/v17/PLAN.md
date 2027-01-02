# Stress and discrimination audit · a supply supervisor

## Question

The blank-board D04 experiment accepts a 470 Ω resistor and a 4.7 µF capacitor despite the previous four-part fixture. Meeting sparse public checks with a simpler circuit is legitimate. Retain D04 without modification. Investigate whether a distinct requirement for a sensitive downstream load changes the set of feasible designs. This is a new development specification selected after inspecting D04, not a hidden retest.

## New brief and comparisons

- Keep every D04 load, time and check. Add a 4.975 V minimum at 20 µs in its existing sag. Check 4.75–5 V at 25 µs intervals from 25 through 1000 µs when the same sag coincides with a 0.5 mA current burst of the same duration. Include the unchanged 100 kΩ load. Add a separate static near-short with a 1 Ω test load, 5 V source and 20 mA maximum supply current at 100 µs. These are artificial design targets, not recommendations for real hardware.
- Apply the same graph language, single submission and physical verification. Use the exact public stock, lot, clearance and independent tolerances. Compare frozen D04 controls with a search over one- through four-part ladders. Include two-stage solutions. Search cannot call the verifier or observe a private acceptance set. Reuse the general nodal model only as an analytical search control. Count part permutations separately from graph families and from independent problems.
- Retain the full case if the starter fails and at least two circuits with different graphs pass native verification. If no solutions exist, preserve the negative outcome and investigate which requirements make the brief infeasible. Document any revised specification separately, without overwriting failed checks.
- Separately enumerate **every labelled public-catalogue circuit with one or two parts**, up to node and pin symmetries. Include unused optional nodes only when physically connected. Test feasible DC graphs before layout and compare the original and extended checks by independent per-gate ablation. For any apparent bypass or nearest miss, verify on a real routed KiCad project before claiming it passes or fails an electrical requirement. Publish scope and counts. No exhaustive claim about more complex topologies, no hardware claim and no model runs.
- A sampled trace can miss excursions. For admitted designs cross-check minimum voltage over the joint pulse window in ngspice and an analytical high-resolution sweep. Report gaps as diagnostics. Keep the discrete public scoring thresholds unchanged.
