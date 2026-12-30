# When a connected trace crosses a gap in its reference plane

[中文说明](../zh.md) · [Frozen design](plan.json) · [Measured paths](summary.json) · [Counts](statistics.json) · [E14 measurements](transfer.json)

[v0.8.1 baseline calibration and corrected statistics](calibration/README.md) · [Physical CI](ci.md)

**16/16 fixed routes passed KiCad DRC and connectivity. Only 8/16 met the
reference-plane rule.** Seven crossed a gap in the connected ground pour.
One ran over ground copper but came within 0.25 mm of its boundary.

![An R08 route crossing a reference-plane void and its unsupported intervals](report.png)

## What the checks mean

A high-frequency return may have to detour around a plane opening.
[TI's routing guidelines, section 3 and figure 3-4](https://www.ti.com/lit/an/slla414a/slla414a.pdf)
give the motivation. This benchmark measures **geometric support**. It has
no field solver, stackup extraction, frequency model or impedance calculation.
The 0.50 mm radius is an explicit experimental requirement. It should not be
interpreted as a universal design rule or as the width of a return current.

The two-layer coupons have front SMD signal terminals and two solid plated
ground terminals. Only CLK segments may change. Each new trial starts with
one open CLK connection and no DRC errors.

1. Compare all protected objects with the host input, refill using KiCad
   10 and compare again. Read the saved tracks and actual B.Cu GND
   `filled_polygon` objects. An editable outline or a cached fill cannot
   substitute for the measured copper.
2. Check for zero non-excluded DRC errors, opens and dangling tracks or vias.
   Preserve other warnings. Follow every CLK segment exactly once from
   pad centre to pad centre. Require a simple chain on F.Cu, 0.25 mm wide,
   using horizontal, vertical or 45° segments, inside the route window,
   at most 46 mm long.
3. Union filled polygons on the requested net and layer. Only a single
   component covering both ground terminal centres can provide support.
   R05 contains a same-net island. Counting it would hide 10 mm of a
   12 mm gap. KiCad reports an isolated-copper warning on that coupon.
4. Subtract that connected plane from each projected centreline segment.
   Convert the clipped intervals to cumulative distance from J1. Merge
   contiguous intervals across bends, keeping both total and longest gap.
   This detects short slits without choosing a sampling pitch.
5. Repeat against the plane inset by 0.50 mm, measured from the signal
   centreline. The inset approximates rounded corners with 64 segments
   per quadrant. The gate also checks the minimum boundary distance.
   Measurements use a 0.000001 mm tolerance.

If any base routing check or the common ground check fails, the score is
zero. Otherwise the score is 100 times the fraction of centreline length
supported by the inset plane. A failure is capped at 99.999. Passing requires
every check, including continuous direct and inset support. Gap lengths,
interval coordinates, coverage, isolated overlap and edge distance are
reported separately. Scores describe this geometry only.

## Paired controls and an open route

The two controls are mirrored routes. Both measure 43.313708 mm with four
bends. The table shows direct centreline gap lengths in mm. The agent
column gives the measured minimum distance from that route to the edge
of its connected reference.

| Case | Challenge | North | South | Agent edge distance |
|---|---|---:|---:|---:|
| R01 | Single opening | 6.000 | 0 | 0.600 |
| R02 | Opposite opening | 0 | 6.000 | 1.000 |
| R03 | Two slits | 2.500 | 0 | 0.600 |
| R04 | Edge proximity | 0 | 0¹ | 1.000 |
| R05 | Floating same-net copper | 12.000 | 0 | 0.600 |
| R06 | Intact plane, negative control | 0 | 0 | 3.000 |
| R07 | Gap across a bend | 4.828 | 0 | 0.600 |
| R08 | Staggered openings | 5.243 | 4.707 | 0.707 |

¹ R04 south fails only the margin check. R06 passes both controls.
R08 blocks both. The model found a 44.142136 mm path through the staggered
openings without being given either fixed path.

The [frozen implementation](https://github.com/Gainlos/copperloop/commit/72c0b8012d57816a8d1118aae4cc1bab4ceb83c6)
records the exact prompt, eight public observations, budget and file
digests. One R08 connection pilot preceded the formal study and is excluded.
Each board received one fresh DeepSeek Flash session with structured
`submit_route` output. The host provides terminal coordinates, rectangular
obstacles, the floating area and constraints. It inserts the endpoints and
converts intermediate waypoints to straight segments. There is no route
menu, solver correction or access to control paths. A failed attempt feeds
its measurements back into the next request. Up to four submitted boards
are allowed. A formatting retry does not create a board.

**8/8 passed on submission one**, using 5,567 input and 17,825 output tokens.
There was no observed correction in this run. The controls test the grading
rule. They do not form a randomized comparison with the agent. The small,
related synthetic layouts do not establish real-board performance.

## Transfer to an archived PCB

![Original and modified thermostat trace with pad-excluded gaps](thermo.png)

The [thermostat source](https://github.com/The-BlackJack/vaillant-789-thermostat/tree/0a238078bbd2c32b7ad64ea541808fe56f7a8fc9)
is pinned and verified by checksum. The transfer command audits the
[v0.7.27 archive](../eco/transverse/README.md), rebuilds the eight distinct
passing proposals within four orders from the second arm and verifies
their original KiCad grades. The 76 starts are repeated conditions on
one PCB. The new diagnostic leaves all earlier scores unchanged.

- Measure the two reworked links with two front SMD terminals, /OPTO_A and
  /K7R. The two other nets end at plated terminals. Their layer transitions
  are outside this diagnostic.
- Select the B.Cu /GND fill component covering the two ground vias at
  (107.1, 124.5) and (139, 134.5) mm. Verify that the component is unchanged
  after the ECO. Exclude portions of the signal centreline inside its
  own pad shapes, since the source and rerouted traces terminate at
  different positions within the pads.
- On /OPTO_A the pad-excluded unsupported length grows from 0.0005 mm to
  **0.900856–1.127748 mm**. On /K7R it stays at zero. The BX group including
  P04 retains its 81.142 ECO score. Its /OPTO_A coverage drops from 99.95%
  to 44.03%. These are areas to inspect. This screen considers pour support
  only and does not infer actual signal performance, alternate paths through
  discrete tracks, reference transfers or other layers.

## Run and verify

```sh
# Offline geometry audit and self-contained HTML from the archived measurements
uv run copperloop return-path report docs/return-path/summary.json
# KiCad 10.x required below. The original run used 10.0.8.
uv run copperloop return-path list
uv run copperloop return-path run
uv run copperloop return-path replay docs/return-path/summary.json
# The following two commands fetch the pinned sources and reproduce the E14 study
uv run copperloop bench fetch
uv run copperloop return-path transfer docs/eco/transverse/summary.json
# Optional paid model run using dsh credentials, with no dsh shell tools
uv run copperloop return-path run --case R08 --dsh
uv run pytest -q tests/test_return_path.py
```

`report` recomputes geometric metrics and checks the trace against the
manifest. It trusts recorded DRC counts. `replay` reconstructs all 24 boards
without model requests and compares the recomputed KiCad evidence, scores
and geometry. The control-only run needs neither model credentials nor
upstream PCB downloads. Each command prints its fresh output directory.

### Grade your own route

```sh
uv run copperloop return-path export --case R01
# On a copy of the exported before.kicad_pcb, change only CLK segments
uv run copperloop return-path grade --case R01 --board edited.kicad_pcb
# Or submit intermediate waypoints in mm. J1 and J2 are added by the host.
uv run copperloop return-path grade --case R01 --waypoints docs/return-path/example.json
```

`grade` returns 0 on pass, 1 for a graded rejection and 2 for an invalid
input such as a protected board edit. Use the exported coupon as the base.
KiCad assigns new UUIDs to each footprint's empty Value, Datasheet and
Description properties on export. The importer aligns just these IDs by
footprint and field in a working copy. All property values and the
identities of pads, footprints and zones remain protected.
