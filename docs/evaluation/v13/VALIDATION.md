# StickHub · paired sense work orders

Stefan Hamminga's StickHub is the only project surviving both screens. The release and source copies have the same full project digest. The two briefs N01 and N02 are **paired development conditions on one local circuit**. Keep the project and every edited derivative local. Retain the project's README and LICENSE.md with the working copy. The hardware is not distributed here.

The project supplies the physical passives and actual wiring at U1 pin 41. Each hypothetical bench condition replaces that pin by a test load, drives the input supply as an ideal source and treats ground as ideal. Additional board loads, real silicon, firmware and parasitics are outside the model. A failing unchanged control indicates a newly imposed requirement. It says nothing about whether the original USB hub works as designed.

## Selection before expanded native validation

The editor and the most robust predicted solution were piloted for both briefs. Each has 3,584 label combinations in a common catalogue. Closed-form enumeration predicts 33 and 12 nominal passes, 21 and 8 including tolerance endpoints. Retain these predictions separately from physical outcomes.

1. For each brief, include every nominally passing selection. Add the 32 nominally rejected combinations closest to the nominal boundary by maximum worst normalized margin. Break ties by catalogue order. Add 16 further rejected combinations ordered by SHA-256 of the case key and sorted compact JSON choices.
2. Include the original, DC-only, minimum-edit nominal, maximum worst-case margin, next best robust and opposite-brief robust controls. Merge identical final choices within a brief for the validation census. Record every selection reason. Never use repeated selections as independent projects.
3. Require zero source drift, no new ERC/DRC/parity violations, preservation of protected PCB elements after native save, and exact agreement between schematic and PCB terminals. Simulate only the recovered three components. Run all 54 samples per design with the version 2 precision from the [resolution study](../v12/RESOLUTION.md). Compare every point and verdict using the same absolute error limits as the authored coupons.
4. Preserve failure rows, runtime faults and unmeasured submissions. One failed comparison or missing trial fails the census. No native verdict for the remaining combinations. The census is an enriched verifier test, unsuitable for estimating an agent success rate.
