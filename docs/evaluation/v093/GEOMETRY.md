# v0.9.3 geometry contract

Each entry in `blocked` represents an **open polygon interior**. The first XY ring is an exterior and the remaining rings are holes. Test every polygon independently. A centreline touching a boundary is clear there unless it enters the interior of a different polygon. The `reference` map and two terminal masks retain their previous meaning. The agent receives this distinction in `brief.blocked_rule` for direct input and MCP queries.

## How the map is built

Each F.Cu obstacle is buffered by half the track width plus 0.20 mm. Clipping extends 0.01 mm beyond the window to avoid a spurious free edge. A pair of overlapping polygons may be combined only if every common boundary point remains on the boundary of the combined polygon. Otherwise that union could turn legal contact into an interior crossing. This packing step reduces serialized map size. Curved offsets are polygonal approximations and the six-decimal map is rounded to the KiCad nanometre grid.

To rank a path, subtract **each polygon's own boundary** from its intersection with the centreline. Take the union of the remaining linework before measuring its length so that overlaps count once. Predicates use integer-valued nanometre coordinates. The submitted route and public JSON use millimetres. This avoids a spurious 0.175736 mm intrusion on a collinear 45° segment when intersecting H2 in floating-point millimetres.

## H2 regression

The H2 start (139.25, 79.5875) lies exactly on adjacent offsets. For 0.30 mm copper the expansion is 0.35 mm. The prior union hid a legal 0.7375 mm pad exit. The new representation preserves it. A 0.10 mm sideways jog inside the pad still enters an adjacent obstacle. Exempting the entire pad would conceal this violation.

Map predictions are advisory. A fresh KiCad run and the exact saved-board verifier determine the grade. Reference-plane gaps exclude terminal pads. Front-side clearance checks have no such exemption.
