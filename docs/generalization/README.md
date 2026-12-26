# Can placement experience transfer to a different PCB?

[中文结果](../zh.md) · [Frozen design and scoring](PROTOCOL.md) · [Machine-readable protocol](protocol.json) · [All 64 trials](summary.json) · [Paired statistics](statistics.json)

On ORBIT every policy passed all eight trials. On RP2040 the adaptive policy passed four of eight and the empty baseline passed three. **The one extra pass occurred with no retrievable candidate.** This experiment does not establish that reusing a search preference improved success on a new PCB.

## Reproduce the comparison

Run these commands from the repository root. Analysis regenerates the projected candidates and checks the recorded grades, trial order and retrieval decisions. It works offline without KiCad or a model key. Open the printed local report to inspect each board, task and trial. Its diagrams show courtyard envelopes, with fixed obstacles in gray and the two moving groups in green and orange.

```sh
uv sync --locked
uv run copperloop place study --cross-board
uv run copperloop place analyze docs/generalization/summary.json
```

For independent geometry checks install KiCad CLI 10. The original run used 10.0.8. The explicit download verifies the pinned PCB, project rules and license files before caching them. Replay regenerates the candidates and trial placements, probes the nets, runs DRC and checks equality with the archived measurements. Model usage and wall time remain observations. All **64/64** trials matched locally.

```sh
uv run copperloop bench fetch
uv run copperloop place replay docs/generalization/summary.json
uv run python docs/generalization/check_x1.py
```

To authorize a new paid experiment, configure the DeepSeek credentials described in the [project README](../../README.md) and add `--live` to the preview command. The default is four blocks per task. Optional `--case X1 --case X2` restricts the run to RP2040. A subset changes the weighting and is not the full experiment.

## What crosses the board boundary?

[Commit 3b1b5df](https://github.com/Gainlos/copperloop/commit/3b1b5df) fixed the design before the first model trial. Only the first global search in each of the first two empty-history blocks of P10–P13 contributes, irrespective of success. For each target, four recipes from the opposite preference supply an objective and three coefficients. No old placement coordinates, part priorities, dimensional caps, grades or other test runs enter a search. The host solves the displaced target geometry anew, deduplicates poses, and physically checks each distinct plan. The source score shown to the agent is the opposite preference evaluated on **this** board.

| Target | Front-side work | Feasible / distinct projections | Best rescored | Empty | Full | ≥70 | Adaptive |
|---|---|---:|---:|---:|---:|---:|---:|
| X1 RP2040 compact | USB resistors and LED | 1/2 | 38.389 | 0/4 | 0/4 | 0/4 | 0/4 |
| X2 RP2040 separated | Same 4 parts, 4 nets | 0/3 | — | 3/4 | 1/4 | 4/4 | 4/4 |
| X3 ORBIT compact | Charger and regulator | 3/3 | 77.889 | 4/4 | 4/4 | 4/4 | 4/4 |
| X4 ORBIT separated | Same 6 parts, 5 nets | 3/4 | 84.696 | 4/4 | 4/4 | 4/4 | 4/4 |

| Policy | Passes | Mean score | Submissions | Tokens | Trials using a prior |
|---|---:|---:|---:|---:|---:|
| Empty | 11/16 | 57.5074 | 26 | 166,253 | 0 |
| Full | 9/16 | 55.2308 | 30 | 177,526 | 12 |
| Fixed ≥70 | 12/16 | 60.6730 | 27 | 161,538 | 8 |
| Adaptive | 12/16 | 60.7695 | 23 | 144,113 | 8 |

The adaptive policy gained one pass and lost none versus empty. The paired change was +6.25 percentage points, with a within-task bootstrap interval of 0 to +18.75 points. Both boards count equally in the full design. The interval only measures variation in these four tasks. Two boards cannot establish a population effect. No trial ended with a runtime error. All policies had three online submissions per trial. The three history policies additionally shared 16 offline searches and 12 distinct KiCad checks, taking 17.76 summed worker seconds. The experiment cannot isolate the extra compute from the benefit of the source preferences.

- [X2 block 3](X2-R03-adaptive.json) shows the adaptive agent solving from scratch when its library was empty. Differences among these arms include stochastic variation.
- [X4 block 3](X4-R03-adaptive.json) shows an actual retrieval. All eight adaptive ORBIT trials used a prior and passed, but the empty baseline was already at ceiling. Its mean score was higher on this board, 84.675 versus 81.556.
- **X1 has no verified 75-point witness.** Of 47 online proposals, 40 failed the routing check and seven cleared the hard gates without reaching 75. A separate [hand-tuned diagnostic](diagnostic.json) cleared every hard gate at 72.273. It was developed outside the model run and is excluded from all statistics. This task may be overly restrictive. Keep it in the frozen denominator and do not attribute its failures solely to the model.

The live trace format recorded four X1 calls with no successful return. Three were repeat inspection or ranking requests. In adaptive block 3 the model requested H01 without retrieving it, after two measured submissions. The request did not produce a placement. The trial scored zero and remains in the data. Across the study there were 106 measured submissions. Replay checks those decisions. The trace writer now marks tool retries explicitly without recording retry text. Archived traces are unchanged.

The next evaluation should require an independently verified passing layout per brief before freezing the dataset and include a target-only baseline with the same extra search budget. It should add more boards with intermediate difficulty before testing for a reliable advantage.

## Upstream projects

- [FakeKeyboardMouse, RP2040 USB-A](https://github.com/david-alvarez-rosa/FakeKeyboardMouse/tree/d3a2dacaa035f87893e38a03540c358adf7cc497/hardware/rp2040-usb-a) by David Álvarez Rosa, [MIT](LICENSE-RP2040).
- [ORBIT](https://github.com/mohamedboubaker/Battery-Powered-STM32-Board-With-USB/tree/a33a81c9199174a9116dfb75a76a126d2341667e/Hardware) by mohamedboubaker, [MIT](LICENSE-ORBIT).

The project split applies to CopperLoop's history. Exposure of public projects during foundation model training is unknown. The measures cover local placement and selected nets only.
