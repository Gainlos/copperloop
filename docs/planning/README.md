# Open local pours · CopperLoop v0.4

A task names a component and sets physical goals. The planner queries the PCB,
locates the nearest GND through via and chooses a layer, rectangle and clearance.
The host checks bounds, KiCad refills the copy, and the planner sees the measured
result before deciding whether to try a new geometry.

[中文说明](../zh.md) · [Objectives](../../src/copperloop/planning/cases.json) · [MCP tools](../../src/copperloop/server.py) · [Spatial queries](../../src/copperloop/planning/geometry.py) · [Verifier](../../src/copperloop/real/grading.py)

## Try a new goal

Use Python 3.11+, uv and KiCad CLI 10.x. Run from the repository root.

```sh
uv sync --locked
uv run copperloop bench fetch
uv run copperloop plan --project stm32 --near C11 --min-area 48 \
  --min-coverage 85 --max-area 90 --radius 7
```

The default `spatial` baseline runs offline after the explicit fetch. It builds a
window around the measured via, compares estimated obstacle areas, and resizes
the window in response to measured area and density. It is a heuristic and can
miss a feasible design. Open the printed `index.html` and select the case.

To let DeepSeek choose the geometry, set `DEEPSEEK_API_KEY` or add `--dsh` to
use your local dsh key. The next command makes billable API requests.

```sh
uv run copperloop plan --project caldera --near B1 --min-area 32 \
  --min-coverage 50 --max-area 100 --radius 8 --protect-net RST --gap 0.35 \
  --strategy feedback --dsh
```

Use `--layer F.Cu` or `--layer B.Cu` to lock a side. The default is `auto`.
`--max-attempts` accepts 1–4 graded trials and defaults to three. Live `single`
allows only one graded trial. The open planner has limits of 20 requests, 18 tool
calls and 40,000 reported tokens per case. A response can cross the token limit
before the agent stops. The provider sees the task and tool outputs, including
PCB metadata, net names, positions, obstacles and measurements.

## What the agent can see

| Tool | Observation or action |
| --- | --- |
| `inspect_pcb` | Board bounds, copper layers, nets, available planes, footprint and via counts, and objective limits. No rectangle, target via coordinates or candidate list is supplied by the task. |
| `locate_component` | Board position of a unique reference. Optionally returns up to 12 pad centers and nets. |
| `find_vias` | Nearest four through vias by center distance, with optional net and radius filters. |
| `inspect_region` | Board margin check and per-side estimates of space occupied by non-ground tracks, vias and pads at a queried clearance. Returns counts and up to two examples per side. |
| `preview_zone` | Validates the proposed GND rectangle and clearance before approval. |
| `apply_zone` | Requests one approval for a fresh copy. Returns actual measurements, failed checks and remaining attempts. |

The host resolves the target again from the original board using the footprint
origin and Euclidean distance to a through via. Ties use x then y. A protected
via is selected on the named net by distance to the target via. The planner
can change its proposed location, size, side and clearance after a failed trial.
The host rejects duplicates, changes outside the task bounds and trials after
a pass or an exhausted budget.

## Acceptance criteria

- The rectangle must contain the target via center. All corners must be within
  the requested radius of the via. The permitted area ranges from the required
  connected area to `--max-area`. The minimum board-edge margin is 0.5 mm.
  Coordinates and clearance use millimeters with up to three decimals.
  Clearance can vary from 0.20 through 0.80 mm without a candidate list.
- The verifier reads the actual refilled polygons of the new zone, clips to the
  proposed window and counts only the contiguous piece covering the target via.
  It measures absolute area and that area's fraction of the full rectangle.
  Disconnected copper and a smaller denominator cannot substitute for the
  minimum connected area. A protected via gap is measured from its outer rim.
- Changes to routing, components, original zone definitions or unrelated fills,
  wrong geometry, insufficient via gap, missing via contact, DRC errors and
  unconnected items invalidate the board. Warnings remain visible. The original
  planes on the supported STM32 board are on internal layers.
- A physically valid trial earns up to 50 points times the lower of the two
  fulfillment ratios, capped at 1. The remaining 50 points require both targets.
  The last trial determines the result. The report uses a common scale across
  proposals and circles the target via. Execution errors count as zero.

## Reproduce and audit

```sh
uv run copperloop bench list --suite open
uv run copperloop bench verify --suite open
uv run copperloop bench run --suite open --strategy spatial
uv run copperloop bench run --suite open --strategy feedback --case op-02 --dsh
```

Only the last command needs a live model. The open suite's `verify` runs the
offline policy and checks for zero credit on the unchanged input and a passing
result within budget. It cannot enumerate continuous geometry. To independently
rebuild recorded edits with no API calls, run

```sh
uv run copperloop bench verify --suite open --replay docs/planning/deepseek-initial.json --case op-01
uv run copperloop bench verify --suite open --replay docs/planning/deepseek-retry.json
uv run copperloop bench verify --suite open --replay docs/planning/spatial.json
```

Replay uses built-in case definitions, pinned inputs, and only the proposed
layer, rectangle and clearance from each attempt. It checks the budget, rebuilds
each trial and compares case-level measurements, score and outcome. See
`replay.json` for fresh measurements. Usage, timing and aggregate counters are
outside this comparison. Replay requires a completed built-in case. Custom
`plan` goals and incomplete runs are excluded. The first batch had an error
on op-02, so its command selects op-01.

## Observations with KiCad 10.0.8

| Run | Case | Chosen layer and size | Clearance | Connected fill | Outcome |
| --- | --- | --- | ---: | ---: | --- |
| [DeepSeek Flash, initial](deepseek-initial.json) | [C11 tool calls](op-01-tools.json) | B.Cu, 7.50 × 7.35 mm | 0.25 mm | 52.62 mm² · 95.46% | Passed |
| Initial batch | B1 | No graded edit | — | — | Token limit |
| [Separate DeepSeek retry](deepseek-retry.json) | [B1 tool calls](op-02-tools.json) | F.Cu, 11 × 9 mm | 0.40 mm | 67.65 mm² · 68.33% | Passed, RST gap 0.4005 mm |

The first batch completed one of two cases. Before the separate B1 run, the query
responses were shortened and the instructions encouraged fewer redundant probes.
The token limit stayed at 40,000. The first failed call sequence did not record
usage. New runs preserve partial tool evidence and usage on agent exceptions.
The archived C11 trace shows the earlier, more verbose tool responses.

The [offline baseline](spatial.json) solved four cases in eight edits. C11 and B1
passed immediately. C9 improved from 75.99% to 76.37% to 77.21%. R6 improved from
96.99% to 97.37% to 97.79%. Both still met their absolute area requirements.
The latter two thresholds were chosen after probing the boards to exercise
feedback. These are calibration cases for regression testing. Only C11 and B1
were tested with a live model. The small runs do not support a model ranking.

## Scope

The open mode operates on isolated copies of the [STM32F4 board and Caldera
keyboard](../real/README.md#inputs-and-provenance) with the same pinned files and
license notices as v0.3.1. Pre-approval is confined to those fixtures. It supports
one rectangular outer-layer GND zone at a time. The scope excludes arbitrary
user boards, internal-layer edits and freeform polygons. The older synthetic and
real suites retain their fixed cases for comparison.

Board edges are reconstructed from lines and sampled arcs. Spatial estimates
use straight tracks and pad envelopes. Corner rounding, island removal and actual
KiCad clearances can change the final fill. Use the original project and its
complete rules for engineering sign-off.
