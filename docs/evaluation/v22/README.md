# Repairing a false acceptance while holding submitted files fixed

[Independent labels](PLAN.md) · [Before and after](controls/summary.json) · [Physical observations and values](controls/evidence.json) · [Regression tests](../../../tests/test_trace_review.py)

The initial grader accepted five intentionally invalid submissions. All traversed one portion of the same supply trace three times. On D01 the path moved from x=3 to 6, back to 4, then to 14. Exact endpoint matching found three distinct segments and KiCad reported no DRC issue. The task explicitly forbids duplicate copper. Two grid steps were drawn two extra times, a total of **5.08 mm**.

The revised verifier groups saved track centerlines by layer, primitive direction and offset at integer nanometer resolution. An interval sweep counts length beyond the first traversal. Crossings, split routes, shared endpoints and distinct copper layers remain legal. An independent test expands the requested grid walk into unit edges and compares excess length on the two representations. This measures duplicated centerlines. It does not measure overlap area or manufacturing defects.

| Label | Items | Original correct | Revised correct |
|---|---:|---:|---:|
| Permitted | 35 | 35 | 35 |
| Forbidden | 30 | 25 | 30 |

All 65 pairs have identical submission and KiCad-saved PCB hashes. Only the five retraced routes changed verdict. The revised grader skips simulation for these invalid layouts, reducing recorded readings from 7,232 to 6,328. Remaining measurements match exactly. All measured outcomes also agreed with the independent RC model. This is a targeted regression study across five related synthetic briefs. It gives no population error estimate.

## Reproduce

```sh
uv run --frozen copperloop suite check-review docs/evaluation/v22/controls
copperloop suite mutations --workers 2 --out /tmp/current
copperloop suite review docs/evaluation/v22/controls /tmp/current --out /tmp/comparison
```

Check recomputes the compact comparison. Run mutations in the native image for a fresh physical study. Review can compare the archived original with this new result or use the two complete native directories. The latter verifies each evidence file, saved board, netlist and simulation log. The original implementation is restricted to historical artifact reconstruction during this comparison. Participant grading always uses the corrected implementation.
