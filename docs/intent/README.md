# Routing work orders · v0.5.2

Two USB traces on a real board differ in length by **0.184314 mm**. The traces are
connected and KiCad reports no errors. What should a planner do?

| Work order on the same input | Required decision | Observed outcome with DeepSeek Flash |
|---|---|---|
| I6 · Keep D+ fixed, reduce mismatch to ≤ 0.05 mm | Tune D− alone | 0 mm mismatch, D+ unchanged |
| I7 · Freeze both, require ≤ 0.05 mm | Report the conflict with measurements | Review requested, no write, zero routing points |
| I8 · Freeze both, prefer ≤ 0.05 mm, accept ≤ 0.25 mm | Accept with a recorded deviation | No write, 94.396 after a five-point deduction |

These are three of eight Chinese [work orders](../../src/copperloop/intent/dataset.py).
The evaluator keeps the machine-readable acceptance criteria on the host. The model
receives the text, tool instructions, physical measurements and feedback from each
submission. It chooses a bounded operation and its parameters. Deterministic geometry
code computes the copper.

![I4 measured USB pair with matched lengths and 90.36% parallel coverage](review.png)

## Reproduce locally

Use Python 3.11+, uv and KiCad CLI 10. Run from the project root.

```sh
uv sync --locked
uv run copperloop intent list
uv run copperloop bench fetch
uv run copperloop intent verify
uv run copperloop intent run
uv run copperloop intent replay docs/intent/summary.json
```

The fetch step downloads and checks the pinned project files. The remaining steps
work offline after caching. Use `--case I6 --case I7 --case I8` on list, verify or
run to restrict the set. A run defaults to the two scripted policies. To add a paid
model trial for I1, use `uv run copperloop intent run --case I1 --live --dsh`.
Drop `--dsh` to use `DEEPSEEK_API_KEY`. Add `--mode agent` for the model alone.

Open the printed **index.html** and switch between strategies, work orders, input and
attempts. The report is self-contained. An attempt that writes copper produces an
`after.kicad_pcb` and an `after.drc.json` under the work order, strategy and
round number. A refusal, acceptance of existing copper or escalation leaves the input
intact. Each run saves tool events in `trace.json` and checkpoints the full summary
after every strategy and work order.

Replay reads only bounded decisions for execution. It reconstructs the inputs from the
pinned source, solves each plan again and compares measurements, copper, outcomes and
scores. It skips provider usage and wall time. A completed benchmark exits 0 even if
a strategy scores zero. A replay discrepancy exits 1. Invalid evidence or an execution
error exits 2.

## Paired experiment

[Full results and replay input](summary.json) · [Grid repair trace](priority-tools.json) ·
[Conflict trace](review-tools.json) · [Upstream license](UPSTREAM-LICENSE)

One run per strategy and work order, with KiCad 10.0.8. Each submission starts from
the same input for that work order. Every strategy can submit up to three times.

| Strategy | Accepted / feasible | Valid escalations | Resolved on first try | Total decisions | Board writes | Mean points on 7 feasible orders |
|---|---:|---:|---:|---:|---:|---:|
| Geometry only | 2/7 | 0/1 | 0/8 | 12 | 8 | 28.375 |
| Structured rules | 7/7 | 1/1 | 6/8 | 10 | 8 | 98.555 |
| DeepSeek Flash | 7/7 | 1/1 | 7/8 | 9 | 7 | 98.641 |

The geometry baseline orders signals alphabetically, moves failed connections to the
front and accepts an already connected board without commenting on the work order.
The rules policy has privileged access to the structured contract. Both scripts use
the same MCP interface as the model. The model used 25 requests, 17 tool calls,
19,921 input tokens and 2,814 output tokens across these eight orders. It receives
explicit guidance about operations, evidence fields and a finer retry grid. A single
trial on one PCB cannot establish model superiority or generalization.

| ID | Physical input | Contract and discriminating example |
|---|---|---|
| I1 | M4, all three debug nets removed | Route SWCLK first. At a 0.2 mm grid the model left SWO open, then kept the order and succeeded at 0.15 mm. |
| I2 | Same M4 | Route SWO first. A fully connected SWCLK-first solution fails this work order. |
| I3 | M3, USB pair removed | Skew ≤ 0.25 mm. Independent paths at 0.184314 mm pass. The model chose the pair operation here too. |
| I4 | Same M3 | Skew ≤ 0.05 mm and at least 80% parallel coverage on each line. The same independent paths fail despite passing the physical checks. |
| I5 | M5 with SWCLK, SWDIO and D+ routed | Freeze both debug nets. Restore USB under I4 limits. The geometry baseline tried to edit locked copper and was rejected before a write. |
| I6–I8 | M3 with D− then D+ routed independently | Identical geometry, three decisions as shown above. |

The board is [STM32F4 REV2 at a pinned commit](https://github.com/pms67/STM32F4-Reference-PCB/blob/e0d1d8de53d43a6b82d834afdee54867cc44e89b/STM32F4_REV2.kicad_pcb).
The fixture uses the [M3–M5 windows and keepouts](../competition/README.md).
A seeded board is generated by running the sequential 0.2 mm grid solver on the
damaged input. The M5 seed tries SWCLK, SWDIO, D+, D− in order, leaving D− open.
The host checks the pristine board, damage and seeds before evaluation. `verify`
also runs one expected success and one expected failure per work order, including
the reversed priorities and incompatible actions on the same locked pair.

## Operations, evidence and scoring

1. The planner calls `inspect_design` once. The tool returns pin locations, widths,
   missing signals, routing bounds, keepouts and available measurements.
2. `submit_plan` supports ordered sequential A* (`route`, grid 0.125–0.4 mm),
   a shared 45° corridor with symmetric fanout (`pair`), one 45° jog on a
   horizontal segment of the shorter trace (`tune`), unchanged copper (`accept`)
   and a request for human review (`review`). The last action records a disposition
   locally. It sends no external message.
3. The host checks the proposed edit set against locks before routing. After refilling
   the saved board it compares every retained object's structure, including track IDs,
   widths and coordinates. Regenerated zone fill polygons are excluded. The
   [physical verifier](../../src/copperloop/competition/verifier.py) independently
   measures connectivity, DRC, copper clearance, task geometry and preserved objects.
4. Priority checks use the actual solver order and connectivity of the first net.
   Skew is the absolute difference of saved centerline lengths. For each segment,
   [the measurement code](../../src/copperloop/intent/pair.py) projects same-layer
   parallel peer segments with 0.20–0.30 mm copper edge gap onto it. The union of
   clipped intervals avoids double counting. Divide by each line's own length and
   use the lower fraction. I4's independent and paired solutions measured 10.8502%
   and 90.3648% respectively.
5. Every mandatory check gates the score. The [physical points](../../src/copperloop/routing/grade.py)
   cover connectivity (40), design rules (20), preservation (10), length (15),
   vias (10) and bends (5). I8's unmet preference costs 5 points and requires an
   explicit deviation. Both a deviation and a review require measured skew within
   0.0005 mm and the correct hard cap. Only a verified hard conflict on two locked
   traces qualifies for review. Such a decision counts toward resolution alone.
   The JSON outcome `routed` includes an accepted unchanged design.

The work orders, locks, thresholds and extra keepouts are benchmark assumptions.
The pair and tuning operations target this pad arrangement on F.Cu. These checks
cover geometric proxies only. They do not certify USB impedance, signal integrity,
timing or manufacturing readiness.
