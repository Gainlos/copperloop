# Agent-guided placement · v0.5.4

A DeepSeek agent sets the search objective and tolerances. A deterministic solver
places the components. A separate KiCad check and A* trial measure the result
before the next decision. The agent never supplies coordinates in this mode.

[Measured results](summary.json) · [P5 tool trace](hybrid-tools.json) ·
[Placement checks and board provenance](../placement/README.md) · [License](UPSTREAM-LICENSE)

![P5 after local refinement](review.png)

## Reproduce

Use Python 3.11+, uv and KiCad CLI 10 from the repository root.

```sh
uv sync --locked
uv run copperloop bench fetch
uv run copperloop place replay docs/cooperation/summary.json
uv run copperloop place run --mode adaptive --case P5
```

After caching the pinned board, both experiments above run offline. Open the
printed index.html to switch rounds, search goals, positions and actual routes.
Replay solves again from every recorded goal and previously reconstructed pose.
It compares these new placements and measured outputs with the archive, excluding
timing and model usage. The older v0.5.3 summary remains replayable.

For a paid trial use `uv run copperloop place run --mode hybrid --case P5 --live --dsh`.
Omit `--dsh` to use DEEPSEEK_API_KEY. With no mode selected, offline runs include
pack, search and adaptive. Adding `--live` also runs agent and hybrid.

## What changed after feedback

P5 uses the P4 USB fixture but tightens the trial length difference from 0.45 to
0.05 mm. The [agent](../../src/copperloop/placement/controller.py) called
`inspect_placement`, then `solve_placement` twice with objective `balanced`, span
target 5.5 mm and span difference target 0.05 mm. It changed only the search scope.

| Scope | U3 center in mm | Angle | Measured length difference | Decision |
|---|---|---:|---:|---|
| Global | 78.5, 52.5 | 180° | 0.15 mm | Fail |
| Refine | 78.6, 52.575 | 180° | 0 mm | Pass |

The [solver](../../src/copperloop/placement/search.py) first ranks legal poses
by excess over applicable span and imbalance targets. Optional `span_cap_mm` and
`balance_mm` can tighten that ranking. Hard grading limits always come from
the host. Straight pad distances approximate future routed lengths.
The secondary objective is total distance for `shortest`, largest distance for
`minimax`, or total plus the range for `balanced`. Global search uses a 0.25 mm
grid and four orientations. Refinement keeps the last orientations and explores
±0.25 mm per axis in 0.025 mm steps. The solver retains up to 48 partial layouts
and avoids resubmitting earlier poses. Each policy has up to three submissions.

## Comparison

| Policy | Tasks passed | First try | Submissions |
|---|---:|---:|---:|
| Direct DeepSeek coordinates | 0/5 | 0 | 15 |
| Fixed global search | 4/5 | 4 | 7 |
| Rules and solver | 5/5 | 4 | 6 |
| DeepSeek and solver | 5/5 | 4 | 6 |

The rules policy selects balanced search for a mismatch requirement, otherwise
shortest. On failure it refines and targets zero imbalance for matched pairs.
The model receives tool guidance suggesting refinement after a mismatch and
sees the same structured limits. It tied the rule-based policy. All three
fixed-grid P5 attempts had a 0.15 mm difference.

This comparison reuses the v0.5.3 direct-model and fixed-search P1–P4 rows after
matching the source, KiCad version and controls. P5 and both cooperative policies
were measured on v0.5.4. Each combination has one sample. Two tasks share the
same USB geometry. These results cover local placement and selected signals on
one STM32 board. They do not establish a model advantage or electrical compliance.
