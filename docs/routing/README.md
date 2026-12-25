# Fixed-placement routing · v0.5.0

Each task removes all tracks and through vias of one signal on the
[STM32F4 REV2 board](https://github.com/pms67/STM32F4-Reference-PCB/blob/e0d1d8de53d43a6b82d834afdee54867cc44e89b/STM32F4_REV2.kicad_pcb).
The host verifies the pinned source checksum, refills its zones, checks the intact
reference and creates a damaged copy. Both modes receive the same damaged input.
The reference is reserved for grading. Each trial starts again from the damaged board.
The model never gets a filesystem tool, the original route or an enumerated set of solutions.

| Level | Signal | Terminals | Challenge | Width |
|---|---|---|---|---|
| L1 | Net-(D4-Pad1) | D4.1, R9.2 | Short, unobstructed connection | 0.50 mm |
| L2 | BOOT0 | R7.2, U2.60 | Avoid foreign copper on the front | 0.30 mm |
| L3 | NRST | J2.10, U2.7 | Reach the back and return using through vias | 0.30 mm |
| L4 | HSE_IN | C15.1, U2.5, Y1.1 | Choose a topology joining all three pads | 0.30 mm |

All pins are front SMD pads. Only L3 permits the back layer. Its **additional benchmark
keepout** covers the full width of the routing window on F.Cu from y = 53.9 to 54.1 mm.
This forces a real layer change. The original design passes it. Via diameter is 0.8 mm
with a 0.4 mm drill. See [the exact centerline windows](../../src/copperloop/routing/board.py).
The pristine board scores 100 in every case. After deletion, KiCad reports 1, 1, 1 and
2 unconnected items respectively and every broken control scores 0.

## Reproduce

Use Python 3.11+, uv and KiCad CLI 10. Run from the repository root.

```sh
uv sync --locked
uv run copperloop route list
uv run copperloop bench fetch
uv run copperloop route verify
uv run copperloop route run --mode both
uv run copperloop route replay docs/routing/deepseek.json
```

Only the fetch step needs network access. The default controls use a chain of pad centers
and a default A* policy in pin order, each with one proposal. Both go through MCP.
Use these commands for billable model calls. Omit `--dsh` to use `DEEPSEEK_API_KEY`.

```sh
uv run copperloop route run --live --dsh --mode both
uv run copperloop route run --live --dsh --case L3 --mode direct
```

- **Direct** submits complete polylines of absolute `[x_mm,y_mm,layer]` points. Layer 0
  is F.Cu and 1 is B.Cu. Repeating xy on the other layer inserts a through via.
- **A* assisted** chooses a pin order, grid spacing, bend penalty and via cost. The
  [router](../../src/copperloop/routing/search.py) adds exact pad axes, searches horizontal,
  vertical and 45° edges, and joins each subsequent pin to the existing tree. Costs use
  the arrival direction. This is a bounded sequential heuristic, with no global optimality claim.
- Both modes must inspect the target first. The live budget allows two obstacle queries,
  three submissions, eight tool calls, nine requests and a 30,000-token usage limit per task.
  Token limits are checked at request boundaries. A response may cross the threshold.
  Each model request has a 60 s timeout and the agent loop has a 150 s timeout.
  DeepSeek Flash is requested with thinking disabled. Invalid tool arguments can consume calls
  without creating a submission. An out-of-window submission consumes a slot without writing copper.
- The worker only computes proposals. The host controls the pinned copy, checks scope,
  measures the saved file after KiCad refill and returns the failed checks for replanning.
  Passing ends submissions. Execution failures remain in the denominator at zero points.

## Score a saved board

The [verifier](../../src/copperloop/routing/grade.py) builds a copper contact graph per layer,
bridges layers at through vias and also checks KiCad's unconnected items. It compares the
multiset of fixed board objects, including other nets, footprints, outline, settings and zone
definitions. Regenerated fill polygons may change. It checks route width, side, via dimensions,
window, 0.5 mm edge margin and the L3 barrier. A 0.2 mm foreign-copper gap uses conservative
pad envelopes. DRC errors, shorts, crossings and dangling track/via findings fail the rule
gate. Other warnings are counted separately. The pinned upstream file has no project settings
file, so KiCad uses its standalone board checks alongside these explicit task constraints.

| Contribution | Points |
|---|---:|
| Proportion of terminal pairs connected on target copper | 40 |
| Design rules pass | 20 |
| Fixed design preserved | 10 |
| Routed centerline length | 15 |
| Via count | 10 |
| Bend count | 5 |

Each quality component is capped at its weight. Length uses `reference / measured`.
Counts use `(reference + 1) / (measured + 1)`. Count a direction change at a degree-two
segment endpoint on the same layer. Collinear splits cost nothing. Length sums all submitted
segments, including overlaps. Incomplete or out-of-spec routes earn no quality points.
The diagnostic score shows the component sum. The official score is zero unless the entire
target is connected, design rules pass, the fixed design is preserved and all task constraints
hold. A fully connected short circuit can therefore score zero.

## Measurements

One paired [DeepSeek Flash run](deepseek.json) with KiCad 10.0.8 gave these results.
The 14 submissions include one rejected L4 edit outside the permitted window.
Inspect the [L2 direct tool transcript](direct-tools.json) and the
[L3 A* transcript](astar-tools.json) to see how the agents selected their inputs.

| Task | Direct score | A* assisted score | Assisted length | Vias | Bends |
|---|---:|---:|---:|---:|---:|
| L1 | 100 | 100 | 2.000 mm | 0 | 0 |
| L2 | 0 | 99.375 | 14.059 mm | 0 | 7 |
| L3 | 0 | 100 | 26.351 mm | 2 | 2 |
| L4 | 0 | 99.155 | 10.040 mm | 0 | 2 |

| Mode | Passed | Mean including failures | Submissions | Input / output tokens | Total agent time |
|---|---:|---:|---:|---:|---:|
| Direct | 1/4 | 25.000 | 10 | 45,918 / 3,732 | 29.15 s |
| A* assisted | 4/4 | 99.632 | 4 | 16,246 / 1,269 | 15.21 s |

The [offline A* control](offline.json) also passed all four, averaging 99.766.
This small sample provides no evidence that model-selected settings improve on the default
router. The [earlier pilot](initial.json) had a different prompt, model thinking settings
and query policy. Direct passed L1 and L4 and exhausted the usage limit on L2 and L3 before
submitting. Assisted passed all four. The runs are reported separately.

![The two-layer NRST result in the offline viewer](review.png)

Open `index.html` to inspect reconstructed geometry, layers, attempts and score details.
`summary.json` contains measurements and usage. Each live or scripted run also saves
tool-only traces, edited boards and raw DRC JSON under the level and mode. CLI status 0
means the experiment completed even if a route failed. Status 1 marks a replay mismatch.
Status 2 indicates an execution or input error.

Replay reconstructs every submitted path and checks measured geometry, pass/fail, component
scores and rejections. It skips model calls. The pilot with missing submissions cannot be
replayed as a complete experiment. KiCad generated random object IDs during the original
legacy imports. Fixed IDs in the released runner make new runs compare error counts strictly.
Against the earlier live recording, five failing attempts have different positive error counts.
The replay records each difference. All eight outcomes, scores and copper geometries match.
Repeating with [the stable-ID replay](replay.json) in the installed wheel matched 8/8
with no error-count differences. Check it with
`uv run copperloop route replay docs/routing/replay.json`.
The order of issue examples and local library warnings can vary independently of the score.

The scope is four local signals on one board. Signal integrity, impedance, return paths,
timing, placement, multi-net congestion and manufacturing sign-off remain outside this suite.
The board and derived examples carry [Philip Salmony's upstream MIT notice](UPSTREAM-LICENSE).
