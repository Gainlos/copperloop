# Component placement · v0.5.3

Can a planner place parts so the **subsequent routes** meet a length budget?
Four tasks move one or two components on an unrouted copy of a real STM32 board.
The planner supplies positions and rotations. A common A* router tries the specified
signals on a second copy, and the host measures the copper KiCad actually saved.

For the USB task, place U3 at (77.5, 52.25) mm and rotate it 180°. Both pad spans
are under 3.5 mm. Both traces connect with no DRC errors. Their routed lengths are
4.25 and 3.60 mm, so the **0.65 mm difference exceeds the 0.45 mm limit**.
Select P4 and **长度差反例** in the report to inspect this control. Switch between
**焊盘直距** (direct distances) and **实际试布** (trial routes).

![P3 placement with two load capacitors and two three-terminal trial routes](review.png)

## Reproduce

From the repository root with Python 3.11+, uv and KiCad CLI 10, run

```sh
uv sync --locked
uv run copperloop place list
uv run copperloop bench fetch
uv run copperloop place verify
uv run copperloop place run
uv run copperloop place replay docs/placement/summary.json
```

After the pinned inputs are cached, all of these placement commands run offline.
Use `--case P3 --case P4` to select tasks on list, verify or run. The default run
compares two deterministic policies. To include a **paid** DeepSeek trial for P4,
run `uv run copperloop place run --case P4 --live --dsh`. Omit `--dsh` to use
`DEEPSEEK_API_KEY`. A single mode can be selected with `--mode pack`, `--mode search`
or `--mode agent --live`.

Open the printed `index.html` locally to compare initial, reference and submitted
positions. A completed run exits 0 even if a policy fails a task. Replay exits 1
on measurement differences. Invalid evidence or an execution error exits 2.
Replay accepts bounded poses, reconstructs each input and recalculates controls,
DRC, tracks, checks and scores. Usage and elapsed time are excluded from matching.

## Measured comparison

[Complete evidence](summary.json) · [Capacitor tool calls](capacitor-tools.json) ·
[USB tool calls](usb-tools.json) · [Work orders](../../src/copperloop/placement/dataset.py)

One run per strategy and task using KiCad 10.0.8. Each attempt starts from a fresh
copy. Up to three complete pose submissions are allowed. The last submission counts.

| Policy | Legal final placements | All checks passed | Submissions |
|---|---:|---:|---:|
| Center-first packing | 4/4 | 0/4 | 4 |
| Pin-distance search | 4/4 | 4/4 | 4 |
| DeepSeek Flash, direct positions | 1/4 | 0/4 | 12 |

All three policies receive the same window, movable sizes and zero-angle pad
offsets, intersecting fixed courtyards, signal pins and limits through
`inspect_placement`. They submit absolute poses with `place_components`.
The reference poses, pre-existing traces and reference lengths stay with the host.
The agent receives failed checks, collisions, measured spans and trial lengths
after each attempt. It used 22 requests, 16 tool calls, 29,963 input tokens and
3,250 output tokens across the four tasks.

- **Packing** places parts in work-order order at the nearest free grid point to
  the window center. P3 met both proximity requirements but the HSE_IN tree took
  11.203 mm against a 10.5 mm limit.
- **Search** enumerates legal 0.25 mm grid positions at four rotations. It keeps
  48 partial layouts ranked first by excess distance and imbalance, then by total
  span. It uses span imbalance as a proxy when the requirement concerns routed
  lengths. Up to three ranked layouts can be tried. The first passed in all four
  cases. [Search implementation](../../src/copperloop/placement/search.py)
- **Direct model** chooses continuous coordinates and one of four rotations.
  Its final P1–P3 proposals overlapped other components. For P4 it kept U3 at
  0° in all three rounds. Its final placement was legal but both spans exceeded
  their limits, and the routed lengths differed by 4.374 mm.

These are small, hand-selected tasks on one board with one sample per policy.
The measurements describe this experiment. They cannot establish general model
rankings or the quality of an entire board.

## Placement and routing contracts

The input is [STM32F4 REV2](https://github.com/pms67/STM32F4-Reference-PCB/blob/e0d1d8de53d43a6b82d834afdee54867cc44e89b/STM32F4_REV2.kicad_pcb)
([MIT](UPSTREAM-LICENSE)). The host checks the pinned bytes and the connected
original, then removes all traces, vias and zones. This leaves **113 unconnected
items** before the probes. Every task starts with displaced components that are
legal but fail the work order. Each original placement must pass after rerouting.
The P4 length-difference control must fail only its route budget.

| Task | Pin pairs | Max spans (mm) | Max routed lengths (mm) | Additional check |
|---|---|---|---|---|
| P1 · Capacitor | C13.1 → U2.31 | 2.8 | 3.2 | Single movable part |
| P2 · Indicator chain | D4.2 → U2.16, R9.2 → D4.1 | 3.0, 2.5 | 3.8, 3.0 | Both D4 and R9 move |
| P3 · Crystal loads | C15.1 → Y1.1, C16.1 → Y1.3 | 2.3, 2.3 | 10.5, 5.8 | Span difference ≤ 0.25 mm, connect U2.5 and R8.2 too |
| P4 · USB protection | U3.3 → J5.3, U3.1 → J5.2 | 5.5, 5.5 | 6.5, 6.5 | Routed length difference ≤ 0.45 mm |

The [writer](../../src/copperloop/placement/board.py) accepts every movable reference
exactly once and only permits position and quarter-turn changes on F.Cu. It updates
absolute pad orientations and leaves local pin offsets intact. The host re-reads
the board, checks the expected structure including UUIDs and pad assignments, and
requires full courtyard containment in the window, a 0.5 mm board-edge margin,
zero positive-area overlaps, zero DRC errors and an unchanged open count.
The geometry uses closed F.CrtYd linework, falling back to the front pad envelope
for fixed parts without a courtyard.

The [grader](../../src/copperloop/placement/grade.py) measures Euclidean pin-center
distances and separately probes every legal layout. It routes on F.Cu in table
order, using 0.2 mm width, clearance and grid step with exact pin axes. The routing
window includes the placement window and all signal pins, expanded by 1 mm. It
connects the target, any other terminals and finally the movable pin. Both P3
lengths include the entire three-pin tree. Earlier copper blocks subsequent nets.
Connectivity, clearance and length are measured on the saved probe. KiCad must
report zero errors, no dangling tracks and exactly the expected reduction in
unconnected items. A failed probe only describes this router and its fixed settings.

Any failed hard check gives zero points. A pass earns 60 points plus 20 each for
total span and total trial length, multiplied separately by the smaller of 1 and
the original-placement measurement divided by the candidate measurement. This
caps the score at 100. Raw distances distinguish layouts at the ceiling.

| Task | Displaced input (mm) | Original positions (mm) | Pin-distance search (mm) |
|---|---:|---:|---:|
| P1 | 8.535 | 2.825 | 1.788 |
| P2 | 12.709 | 4.788 | 2.963 |
| P3 | 29.860 | 14.585 | 12.455 |
| P4 | 29.448 | 10.900 | 5.850 |

All values in this table are **total trial trace lengths**. The original positions
use the same router as the candidates. Only the selected signals count. The
benchmark does not evaluate whole-board congestion, power or ground return paths,
impedance, EMC, assembly or production readiness.

Each workspace contains `before.kicad_pcb`, `unrouted.kicad_pcb`, the upstream
license, report and `summary.json`. Under each task are `input`, `reference`,
policy directories and, for P4, `skew`. Compare `placed.kicad_pcb` and
`probe.kicad_pcb` with their DRC JSON files in each round. Illegal placements skip
routing. Runs also save the public observation and tool trace without model prose.
