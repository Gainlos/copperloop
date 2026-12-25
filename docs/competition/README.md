# Multi-net routing · v0.5.1

Can a planner reconnect several signals through the same narrow channels, then fix
a blocked signal without tearing up unrelated work? Each strategy controls **net
order and rip-up scope**. The A* router, damaged input, grid and verifier are fixed.

In M5, the first pass connects SWCLK, SWDIO and USB_D+. USB_D− has no route on the
remaining grid. The [selective heuristic](selective-tools.json) keeps both debug
signals, removes USB_D+ and routes USB_D− before USB_D+. [DeepSeek](agent-tools.json)
removes all three connected nets and replans the whole group. Both repairs pass.

![M5 round two with both debug nets retained](review.png)

## Reproduce

Use Python 3.11+, uv and KiCad CLI 10. The following commands run from the repository root.

```sh
uv sync --locked
uv run copperloop compete list
uv run copperloop bench fetch
uv run copperloop compete verify
uv run copperloop compete run
uv run copperloop compete replay docs/competition/summary.json
```

Fetching downloads the pinned upstream boards and verifies their checksums. After that,
the commands above work offline. The default run compares four scripted policies over
MCP. A live run costs model tokens. For example, to add DeepSeek Flash to just M5, run
`uv run copperloop compete run --case M5 --live --dsh`. Omit `--dsh` when using
`DEEPSEEK_API_KEY`. Supply `--mode agent` to run only the model, or use a single
offline mode such as `--mode selective` without `--live`.

Open the printed `index.html` from a run or replay to compare rounds, switch policies,
and inspect copper, priority, blocked networks, DRC and scoring. Each workspace includes
the original board, the damaged boards and a summary. Each measured round has a fresh
`after.kicad_pcb` and its KiCad DRC JSON. Runs also save tool calls and results without
model prose. A completed experiment exits 0 even if a strategy fails to route a case.
A replay mismatch exits 1. Invalid inputs and execution errors exit 2.

## Why order matters

Each task removes all tracks of two to four signals from the same
[STM32F4 REV2 board](https://github.com/pms67/STM32F4-Reference-PCB/blob/e0d1d8de53d43a6b82d834afdee54867cc44e89b/STM32F4_REV2.kicad_pcb).
The board, pads and fixed copper come from the project. **The rectangular keepouts
are benchmark additions**, chosen to expose ordering failures without invalidating the
original routes. They apply to new target copper only. Red bands show them in the viewer.
See [exact bounds and widths](../../src/copperloop/competition/engine.py).

| Task | Signals | Feasible one-pass orders |
|---|---|---:|
| M1 | SWCLK, SWO | 1 / 2 |
| M2 | SWCLK, SWDIO | 1 / 2 |
| M3 | USB_D+, USB_D− | 1 / 2 |
| M4 | SWCLK, SWDIO, SWO | 3 / 6 |
| M5 | SWCLK, SWDIO, USB_D+, USB_D− | 6 / 24 |

`verify` executes every permutation on a fresh input, including a full refill and
KiCad DRC for every output. Each released case must have at least one passing and
one blocked order, zero DRC errors and one unconnected item per blocked network.
Every intact reference scores 100 and every damaged input scores zero. The 36 orders
appear under `calibration` in [the evidence](summary.json). Only the evaluator enumerates
them. The planner receives no reference geometry or successful order list.

All targets use front SMD pads, F.Cu traces and a 0.2 mm minimum gap. Widths are
0.3 mm for debug and 0.261112 mm for USB. A* uses a 0.2 mm grid plus exact pin axes,
orthogonal and 45° edges, a 0.25 turn penalty and fixed pin order. Every routed signal
immediately becomes an obstacle. On failure the worker still tries the remaining nets.
The conflict hint identifies tracks within the required gap of the failed net's
independently computed solo route. It is a local explanation. A different solver or
grid may find other paths.

## Policies and measurement

All policies use `inspect_networks` followed by `route_networks(order)` on the same
[MCP server](../../src/copperloop/competition/server.py). The first call must name
every target exactly once. A repair must include every unresolved net. Listing an
already routed net tears it up before the round starts. Omitting a routed net
locks its geometry. The host checks retained paths before writing and independently
reconstructs connectivity and cross-net clearance on the saved board.

| Mode | First pass | Repair rule | Round budget |
|---|---|---|---:|
| fixed | Alphabetical | None | 1 |
| longest | Descending straight pad-to-pad span | None | 1 |
| promote | Alphabetical | Move failed nets first and reroute the whole group | 3 |
| selective | Alphabetical | Route missing nets, then only the indicated blockers | 3 |
| agent | Model-selected | Model chooses order and which routes to retain | 3 |

The three repair policies stop when the whole group passes. Duplicate orders are
rejected. In this experiment DeepSeek Flash was requested with thinking disabled,
at most seven model requests, six tool calls, 18,000 tokens checked at request
boundaries and a 150 s agent timeout per task. Execution errors count as zero.

The [verifier](../../src/copperloop/competition/verifier.py) applies the
[v0.5.0 quality weights](../routing/README.md) once to the entire group. The
connectivity component awards up to 40 points in proportion to the number of connected
nets. Aggregate length, via and bend counts are compared with the original group.
Vias are disallowed in this suite. If a net remains disconnected, a task constraint
fails, fixed design changes or design rules fail, the official score is zero. Round
count, attempted net routes, rip-ups and tokens remain separate from geometry quality.
Each rip-up counts one previously routed net removed in one round, even if redrawn
identically. Attempted net routes exclude the solo searches used for diagnostics.

## Recorded results

One run per policy and case with KiCad 10.0.8. The selective control was added after
the initial four-policy run. Both used byte-identical input boards. The evidence
combines those measurements with the separate exhaustive calibration.

| Policy | First pass | Final | Recoveries | Net routes | Rip-ups | Mean score |
|---|---:|---:|---:|---:|---:|---:|
| Fixed | 1/5 | 1/5 | 0 | 13 | 0 | 20.000 |
| Longest first | 2/5 | 2/5 | 0 | 13 | 0 | 39.391 |
| Full reorder | 1/5 | 5/5 | 4 | 24 | 7 | 99.203 |
| Selective | 1/5 | 5/5 | 4 | 21 | 4 | 99.203 |
| DeepSeek Flash | 1/5 | 5/5 | 4 | 24 | 7 | 99.118 |

The model used 13,026 input and 829 output tokens. It chose the same initial order as
the alphabetical control on all five tasks. In the two larger groups it replanned all
nets. Selective repair avoided three of seven removals with the same pass count.
This is a small, deliberately order-sensitive suite from one board. It does not
establish a general policy ranking. USB signals are graded as separate conductors.
Differential-pair coupling, skew, impedance, signal integrity, placement and production
sign-off remain outside the scope.

Replay feeds only the recorded orders to a new router. It compares retained and
removed nets, conflicts, paths, measured copper, checks and scores for every round.
It does not reproduce model decisions, timing, usage or the independent exhaustive
audit. Run `compete verify` to repeat that audit. Upstream board data and derived
examples carry [Philip Salmony's MIT notice](UPSTREAM-LICENSE).
