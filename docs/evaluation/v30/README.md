# Does the plotted copper connect the intended pins?

[Study plan](PLAN.md) · [Decoder](../../../src/copperloop/fabrication/geometry.py) · [Plot files embedded as text](controls/plots.json) · [Measured results](controls/summary.json) · [Relation to full acceptance](../v31/README.md)

The verifier created 44 fresh KiCad projects from 45 known controls across D01–D05 and P01. One invalid catalogue entry was rejected before compilation. Each valid design went through ERC, schematic netlist export, refill, DRC and board save. The verifier then exported six Gerbers from those saved bytes and decoded all 264 files.

**36 passed this manufacturing check. Seven had open networks and one shorted VIN to GND.** The result matched the DRC gate on all 44 files. These are selected regression examples. They cover 440 plated holes and 301 plotted trace strokes. A valid artwork comparison says nothing about program timing, procurement or analog response.

![Two-layer copper reconstructed from a saved P01 manufacturing export](cam.png)

## What the instrument sees

The decoder supports the specific KiCad 10.0.8 metric, absolute, 4.6 output for two copper layers with round through-hole lands, straight tracks, two masks, a rectangular outline and plated drills. Unsupported operators, apertures, polarity and coordinate formats stop decoding. It compares exact nanometre coordinates and apertures against the declared design. On one side, circular flashes and swept line segments join when their physical shapes meet. Aligned plated lands connect the two sides. An ordinary track crossing across opposite layers does not create a contact. Network names in the plot never decide connectivity. Pin positions come from the accepted placement. Film-to-board alignment, missing holes, both lands and both mask layers are checked separately.

A second check deliberately changes only P01's manufacturing files after DRC. Seven altered outputs failed measured gates, including missing copper, an extra bridge, bad width, shifted mask, missing or enlarged drill and altered outline. Two were rejected before measurement because of swapped layers or an unsupported operation. Changing only a net annotation left the geometry unchanged. This small profile does not handle general production artwork, planes, arbitrary apertures, slots, manufacturing tolerances, impedance or factory yield.

## Reproduce

```sh
uv run --frozen copperloop fabrication check docs/evaluation/v30/controls
```

This re-parses the recorded plots, checks byte digests and the fixed set of proposals, and reapplies mutations. It trusts saved board and DRC evidence. For a native run in the pinned KiCad environment, choose new output directories.

```sh
copperloop fabrication controls --out /reports/drawings
copperloop fabrication audit /reports/drawings --out /reports/record
copperloop fabrication grade P01 patch.json --out /reports/example
```

The last command isolates the CAM check. Use `design.json` with D01–D05 or `patch.json` with P01. The KiCad status and the artwork verdict are independent. A positive artwork result may correspond to a failing product. Fresh timestamps can alter raw Gerber hashes. Reproduction checks geometry and evidence within the new run.
