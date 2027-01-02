# Boundary audit of indicator path acceptance

The participant contract requires each segment to advance by at least 0.01 mm on its largest axis. It permits six decimal places in mm. In a preliminary check, splitting a valid orthogonal connection exactly at the limit was rejected in five of nine locations. Subtracting binary floats produced both 0.009999999999990905 and 0.010000000000005116 for equal decimal displacements.

Use the three fixed L01–03 primary drawings. On each of three paths per drawing, split the first segment at one of 9,999, 10,000 or 10,001 nm. Leave both endpoints and the total copper path unchanged. Also keep all three original submissions as controls. The expected input classifications follow from the written limit using integer nanometres. Generate the untouched files and record the original validator verdicts before changing the implementation.

For each of the 30 files, require an identical submitted hash in the comparison. For 21 allowed files additionally require fresh KiCad ERC, DRC, parity, saved geometry checks, unchanged electrical results relative to the working reference and an independent numerical cross-check. Require the nine shorter files to be rejected before native simulation. Keep input classification distinct from native evidence. This purpose-selected test addresses one source of false rejection on three known boards.
