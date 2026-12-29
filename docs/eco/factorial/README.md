# Is it the letter Y or the second position?

[中文说明](../../zh.md) · [Original X–Y answers](../referee/README.md) · [Repeat study](../consistency/README.md) · [New Y–X answers](summary.json) · [Counts](statistics.json)

Swapping only the positions changed **6/18** decisions. Swapping only the
letters changed **2/18**. In this pilot two cards consistently chose the
second position. No card consistently chose a specific letter across all
four presentations. Five always selected the same strategy, and two showed
a mixed pattern.

![Switch between the selected strategy, letter and displayed position](report.png)

## The four presentations

C denotes v0.7.14 recovery and T denotes the v0.7.16 translation policy.
These names never appear in the model input.

| Cell | First | Second | Source | Passed starts | Submissions |
|---|---|---|---|---:|---:|
| 1 | X = C | Y = T | v0.7.18 | 62 | 221 |
| 2 | X = T | Y = C | v0.7.18 | 73 | 227 |
| 3 | Y = T | X = C | new | 76 | 221 |
| 4 | Y = C | X = T | new | 70 | 221 |

- Compare cells 1–4 and 2–3 for letter changes at fixed strategy positions.
- Compare cells 1–3 and 2–4 for position changes with fixed letter assignments.
- Decode every answer to C or T before counting a change. These contrasts
  share answers and each cell has just one answer per card.

The [runner](../../../src/copperloop/eco/paired/factorial.py) reads the
first round by digest. In each new request it writes Y before X in the
user's JSON text while leaving every association, numeric value and remaining
field unchanged. The prompt hash covers the string with its actual key order.
The tool schema and instructions continue to mention X before Y in all cells.

## Interpretation

All four cards that consistently followed Y in the [earlier experiment](../consistency/README.md)
lose that pattern in at least one new presentation. Two follow the last
position in all four. The 36 calls across the four cells used 25,272 input
and 1,695 output tokens. Eighteen calls were new. The X–Y observations were
collected earlier, so collection time and model variability can affect the
contrast. The 76 starts reuse trajectories from four seen boards, including
36 starts where both solvers agreed throughout. The best cell is a descriptive
result. It does not establish a preferred prompt for unseen boards.

## Reproduce

```sh
uv run copperloop eco factorial
uv run copperloop eco report docs/eco/factorial/summary.json
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/factorial/summary.json
```

The first command writes the new anonymous inputs without model calls. The
second regenerates the report. Replay also checks all 480 archived submissions
and the shared probes against KiCad. All accept `--panel PATH` and
`--baseline PATH` for relocated v0.7.16 and v0.7.18 summaries. Only
`uv run copperloop eco factorial --live --dsh` requests 18 new billable
answers. Omit `--dsh` to use the environment key.
