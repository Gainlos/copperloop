# Does ordinary run-to-run noise explain the reversals?

[中文说明](../../zh.md) · [First round](../referee/README.md) · [Two additional rounds](summary.json) · [Counts](statistics.json)

Across three rounds the same four cards always produced opposite choices
when the recovery options switched places. For those cards the model chose
**Y all six times**. Only one other card varied under an identical prompt.
Both of its continuations pass, so the variation is invisible in pass counts.

![Per-card strategy choices across three rounds and two orders](report.png)

## Counting changes of strategy

| Comparison within each of nine cards | Disagreements | Rate |
|---|---:|---:|
| Same order, all three pairs of repeats for both presentations | 2 / 54 | 3.7% |
| Different orders, each of three answers against all three others | 42 / 81 | 51.9% |
| Different orders in the same round | 14 / 27 | 51.9% |

All comparisons decode the choice back to the underlying policy first.
For example, Orbit card 4 selected translation three times in the original
presentation. In the reversed presentation it selected translation once
and the other policy twice. That gives two within-order disagreements, six
across orders, and two when matched by round.

Each answer participates in several pairs. These denominators describe
comparisons, not independent trials. Y was always the second candidate, so
label and position remain confounded. There are nine distinct decisions on
four known boards. No population or significance claim follows.

## Fixed inputs and real calls

The [runner](../../../src/copperloop/eco/paired/consistency.py) pins the
first-round digest and reuses its 18 answers. It reverses the request
schedule for round two, then rotates each block of nine by one for round
three. Every additional request has a fresh conversation with the original
model, instructions, temperature, schema and exactly the original prompt
bytes. No form of the other answer is shown. Each of the 36 new records
is bound to a round, schedule slot and prompt hash.

All 54 calls combined used 37,908 input and 2,543 output tokens. In **each**
round, mapping choices onto the existing physical continuations yields
62/76 in the initial presentation, 73/76 after swapping, and 76/76 for both
the disagreement fallback and the geometric rule alone. The model selected
a solver. It did not receive new probes or new attempts.

## Reproduce

```sh
uv run copperloop eco consistency
uv run copperloop eco report docs/eco/consistency/summary.json
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/consistency/summary.json
```

The first command prepares the repeat plan without model calls. Report uses
the frozen panel and first round in this repository. Relocate them with
`--panel PATH` and `--baseline PATH`. Replay also verifies all original
probes and 480 submissions with KiCad. Only the explicit command
`uv run copperloop eco consistency --live --dsh` makes 36 new billable
DeepSeek requests. Omit `--dsh` to read the key from the environment.
