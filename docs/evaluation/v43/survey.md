# Read-only geometry tools for SNS07

The host obtains a certified original once and supplies only its PCB bytes to both functions. Neither API accepts a filename or a candidate design. A byte change, a mutable buffer or an input larger than 512 KiB fails before board parsing. Each answer carries the source SHA-256, board bounds, millimetre units, `drc_checked=false` and explicit limitations.

```python
from pathlib import Path

from copperloop.extension.trial import original
from copperloop.pool.catalog import CACHE
from copperloop.studio import survey

base = original(Path("docs/evaluation/v42"), CACHE)
pcb = base.snapshot[base.paths["pcb"]]
sites = survey.anchors(pcb)
pin = next(s for s in sites["items"] if s.get("ref") == "J1" and s.get("pad") == "2")
offset = 0
while offset is not None:
    page = survey.window(pcb, *pin["xy_mm"], radius=1, offset=offset, limit=4)
    print(page["total"], [item["kind"] for item in page["items"]])
    offset = page["next_offset"]
```

The original connector's J1.2 has a through-hole PWM pad on both copper layers. In the frozen source the example returns six local objects over two pages. They include a pad, a courtyard, two track envelopes and the two ground zone outlines. None of the returned positions is ranked for suitability.

## Semantics and bounds

- `anchors` lists original copper pads, vias and distinct segment endpoints on /LED_PWM and GND. Coincident endpoints already represented by a pad or via of the same net on the same layer are omitted. Track interiors and pour interiors are outside this finite list.
- `window` takes a centre inside the inclusive board outline and a positive radius up to 15 mm. It intersects the closed axis-aligned square with object bounds. Coordinates are absolute millimetres, increasing right and down. A rectangle is ordered as minimum x, minimum y, maximum x, maximum y. Returned items describe the entire matching source object, so a crossing track may have both endpoints outside the window.
- Offset ranges from 0 to 4096 and limit from 1 to 64 with a default of 32. Follow `next_offset` until null. The source order is fixed and repeated queries return independent JSON objects. Numeric fields reject booleans, NaNs and infinities.
- Bounds include track widths, pad and hole sizes, front courtyard interiors, silkscreen graphics and estimated single-line text extents. A rectangular envelope can overstate diagonal, round or irregular shapes. No clearance is added. Edge records follow the board cut centreline. Non-copper apertures are separate from conductive pads. Keepout entries list the prohibited operations. Source annotations, fabrication drawings and 3D bodies are omitted.
- A zone outline is a bounding rectangle. `source_fill_at_center` tests the centre against the stored filled polygons, including their cutouts. This is a sample of pre-existing fill. Changed copper requires native refilling and checks. Neither API certifies electrical continuity, routing access, clearances or manufacturability.

## Verification

The pinned development board supplied 54 anchors. PWM accounted for two pads and seven additional track endpoints. GND accounted for thirteen pads, four vias and twenty-eight additional endpoints. Each was rediscovered in a local query of radius 0.0001 mm. All target pad positions agreed with a separate trigonometric transform. Six broad windows gave identical records and order with page sizes 11 and 64. The automated suite uses synthetic geometry exclusively.
