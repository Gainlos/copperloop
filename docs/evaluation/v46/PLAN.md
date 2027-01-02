# Repeat the port transfer calibration

Inherit the [development design](../v45/PLAN.md), [orders](../v45/BRIEF.md), intake, 27 assignments, budgets and native gates. Require identical participant assignments across versions. Include hidden Datasheet and Description properties with stable IDs on new footprints, mirroring KiCad defaults. Keep geometry unchanged. Require exact saved-board hashes across independent runs.

One narrow exception to diagnostic byte equality applies to the deliberately broken CTL01 GPIO9 **negative control only**. At (79.175, 93) two front segments share an endpoint. Without a via the back escape is disconnected. KiCad may name either front segment and list either item first. The [record](witness.json) pins the exact multiset of all other diagnostic hashes, the three segments and precise contents of the single open error. Enumerate four full digests before measurement. Require both in that set, one open, physical failure, no other record difference and no breach of another gate. Retain both digests, item orders and exact-equality flag. Any other mismatch withholds qualification.

A recheck uses stored observations. A new two-batch execution requires the pinned inputs and local native image. These are public development orders. The participant sees a board directly. No model result, safety certification or held-out estimate is in scope.
