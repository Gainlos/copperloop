# Can an agent choose between two ECO recovery policies?

[中文说明](../../zh.md) · [Frozen trajectories](../translate/README.md) · [Answers](summary.json) · [Per-start results](statistics.json)

DeepSeek changed its selection on **four of nine distinct decisions** when
the same two options appeared in the opposite order. All four changes kept
the label Y. The original presentation passed 62 starts, the reversed one
73. Falling back to the geometric rule on disagreements reached 76. The rule
alone reached the same result, without a model call.

![Two anonymous options and the effects of reversing their order](report.png)

| Policy selected at first disagreement | Passed / 76 | Submissions across selected traces |
|---|---:|---:|
| Always use v0.7.14 | 57 | 259 |
| Always use v0.7.16 | 61 | 221 |
| Use v0.7.16 only on simultaneous contacts | 76 | 221 |
| DeepSeek, v0.7.14 shown as X | 62 | 221 |
| DeepSeek, v0.7.14 shown as Y | 73 | 227 |
| Agree or defer to simultaneous contacts | 76 | 221 |

## One real model choice, two archived continuations

1. Audit the complete [v0.7.16 panel](../translate/summary.json) against its
   pinned digest. The two policies used the same single six-pair probe and
   identical submissions up to their first different move. Each path stays
   within the original four submissions. The 36 identical paths need no choice.
2. At the first disagreement, regenerate both moves from the common prefix.
   The [card builder](../../../src/copperloop/eco/paired/referee.py) includes
   geometry, constraints, counts of earlier contacts, remaining budget, offsets,
   order and length estimates. It omits board names, reference designators,
   strategy names, subsequent actions, grades and frequencies.
3. The 40 disagreements reduce to nine distinct public inputs. Each went to
   a fresh DeepSeek Flash conversation twice. Only X and Y were exchanged.
   Alternate which presentation runs first. Each request accepts one structured
   choice and a category, with no repair call. Across 18 requests the provider
   reported 12,636 input and 848 output tokens.
4. Follow the **entire** saved trajectory of the chosen policy. The results
   measure strategy selection on frozen continuations. The model did not route
   new geometry or receive another submission budget. The simple comparator
   selects v0.7.16 if both movers hit fixed neighbours in the latest failure.
   Its totals match [v0.7.17](../bilateral/README.md) here.

The four changes cover 17 starting conditions. Reversing options recovered
ten Flight starts and four Orbit starts but lost three MIDI starts. The
model saw each presentation just once. Run-to-run variability and order
effects are still confounded. The 76 starts belong to four known boards.
Identical cards get the same answer across all occurrences. Scores count
starts, not independent model decisions. Saved responses are auditable
records, without provider attestation.

## Reproduce from the repository root

```sh
uv run copperloop eco referee
uv run copperloop eco report docs/eco/referee/summary.json
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/referee/summary.json
```

The first command produces anonymous inputs without contacting a provider.
Report verifies the design, question hashes, response schema, mapping and
counts. Replay additionally rechecks all 480 original submissions and their
probes on the pinned boards using KiCad. The three commands use the panel at
`docs/eco/translate/summary.json` by default. Pass `--panel PATH` to relocate it.

To collect **18 new billable** structured responses, run
`uv run copperloop eco referee --live --dsh`. Omit `--dsh` to use
`DEEPSEEK_API_KEY`. The command never sends PCB files or the complete archive.
