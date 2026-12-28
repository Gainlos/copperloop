# Which placement repairs transfer to a new PCB?

[中文结果](../zh.md) · [Frozen methods](PROTOCOL.md) · [State manifest](protocol.json) · [Measurements and decisions](summary.json) · [Paired statistics](statistics.json)

Five policies retried the same failed placements with identical instructions. Full recovery passed two more public starts than the original solver on the development boards. On the two new boards each passed 11/12, with one gain and one loss. **The development advantage did not carry over to this sample.** The original solver remains the default.

## Primary result

Each admitted task contributes one public displaced starting layout. The numbers in parentheses are mean retained scores, including zero on hard failures.

| Policy | RP2040 + ORBIT | FLIGHT + THERMO | New-board retries |
|---|---:|---:|---:|
| Full v0.6.2 recovery | 18/19 (89.94) | 11/12 (84.59) | 13 |
| Latest anchor only | 18/19 (89.94) | 12/12 (85.37) | 13 |
| Skip pad exit estimates | 16/19 (81.34) | 12/12 (89.11) | 14 |
| Single guided branch | 17/19 (88.96) | 12/12 (83.41) | 13 |
| Original solver | 16/19 (79.24) | 11/12 (83.71) | 15 |

All policies passed all eight FLIGHT starts. On THERMO, full recovery solved 02S where the original failed, and lost 01S where the original passed. The three ablations all recovered **the same** missing pass. On RP2040, disabling exit estimates lost 02C and 03C. On ORBIT the single branch lost 03S.

## How the controls work

- [3985c5a](https://github.com/Gainlos/copperloop/commit/3985c5a) fixed the source revisions, switches and admission protocol. New boards were screened for clean source DRC and usable geometry. Calibration used seed 63 and at most four circuit pairs per board. All 12 generated tasks had a failing start and an independently verified passing witness. [Admission archive](admission.json) · [Public tasks](tasks/)
- [e92eaf3](https://github.com/Gainlos/copperloop/commit/e92eaf3) pinned the tasks and model schedule. [def39b2](https://github.com/Gainlos/copperloop/commit/def39b2) pinned the 88 input states before the five-way comparison. The solver sees the public view and its own history. Supply only the individual task to an agent.
- Each trial starts from the same KiCad-verified failure. The first retry uses the public feedback rule. The second uses global minimax with reversed component priority, coefficient 5 on the preferred objective and spread 2. Goals are fixed before branching. The host may adjust scope and coefficients according to recovery policy. All arms stop at the first feasible score of at least 75, keeping the best measured result if retries run out.
- **Latest** changes the search anchor only. **No access** disables pad exit costs in both search and ranking while retaining fault-driven priority. **Single** reallocates the whole beam of 48 to repair. The original solver supplies a separate reference. Beam width and retry limits are matched. Candidate counts and computation may differ.
- The 440 trials requested 552 retry measurements. Including the starts, KiCad verified 257 distinct task/pose combinations. A per-task cache supplies identical measurements only after independent proposal selection. Indices such as M002 refer to the same physical record across arms of a task. The gain, loss and difference columns always compare full recovery against the named arm.

## Secondary failures and model runs

| Source | Full | Latest | No access | Single | Original |
|---|---:|---:|---:|---:|---:|
| Development, local search | 20/24 | 20/24 | 17/24 | 19/24 | 18/24 |
| New, local search | 18/18 | 18/18 | 18/18 | 18/18 | 18/18 |
| Development, model first attempt | 5/11 | 5/11 | 4/11 | 11/11 | 4/11 |
| New, model first attempt | 4/4 | 4/4 | 4/4 | 4/4 | 4/4 |

Each source is deduplicated by task and pose. The sources can overlap. The model rows use the first failures from [56 prior trials](../recovery/summary.json) and [12 new trials](models.json). Only the initial layouts carry over. All later requests are controlled. Six additional single-branch passes came from four RP2040-02C states and two RP2040-03C states. In all six, full recovery selected the guided branch on both retries. The split still changed the width available for guided search.

In a **separate end-to-end run**, DeepSeek Flash with recovery passed 8/12 immediately and 11/12 after up to three submissions each, using 18 submissions and 78,923 tokens. On [THERMO-01S](THERMO-01S-trace.json), its scores were 0, 67.392 and 53.736. The controlled retries on that same model failure use different goals. The model sample has no live original-policy control. It cannot establish an improvement in live model success.

## Exploratory interaction check

THERMO-01S was selected **after** observing the primary results. Its public start exceeded the /OPTO_C span limit. Full recovery next connected the net with 15.626 mm of track against a 14.5 mm budget. Both failed layouts received zero points and tied on the fault counts, so backtracking returned to the earlier one. Keeping the latest layout yielded a larger group gap of 4.29 vs 3.29 mm in the final proposal.

| Exit estimate | Independent restart | Best anchor | Latest anchor |
|---|---|---:|---:|
| On | On | 70.630 | 80.011 |
| On | Off | 75.457 | 75.457 |
| Off | On | 86.669 | 86.669 |
| Off | Off | 90.782 | 90.782 |

[All eight combinations](interaction.json) were remeasured separately and excluded from the primary counts. This single counterexample motivates testing a better tie-break rule on fresh tasks. Several tasks share components, and only two projects are new. The study measures local placement and selected signal probes. It cannot establish a general ranking or whole-board manufacturability.

## Reproduction

Run from the repository root. Preview the exact manifest or render the self-contained report without KiCad, credentials or paid requests.

```sh
uv sync --locked
uv run python docs/ablation/ablate.py
uv run python docs/ablation/ablate.py --report docs/ablation/summary.json
```

The offline audit checks source alignment, retry instructions, anchors, scoring, beam allocation, candidate ranking and retained decisions. To rerun geometry, searches and probes from scratch, install KiCad CLI 10 (tested with 10.0.8) and run the following.

```sh
uv run copperloop bench fetch
uv run copperloop place calibrate --replay docs/ablation/admission.json
uv run python docs/ablation/run_model.py --replay docs/ablation/models.json
uv run python docs/ablation/ablate.py --replay docs/ablation/summary.json
uv run python docs/ablation/interaction.py --replay docs/ablation/interaction.json
```

Use `ablate.py --run` to create a fresh comparison against the pinned starts. Add `--workers 2` to reduce concurrency. The report's live and exploratory sections display the published archives. Model replay uses recorded requests and retains original usage and timing. Only `uv run python docs/ablation/run_model.py --live --dsh` authorizes 12 fresh paid trials with local DeepSeek credentials. It writes a separate workspace.

## Upstream projects

- [ESP32 Flight Controller Rev2](https://github.com/shazmeenShz/ESP32-Flight-Controller/tree/d6dfbbb90a5bd5004c119a9a1ffc37b7ca904f28/Rev2/KiCad) by Shazmeen Siddiqui, [MIT](LICENSE-FLIGHT).
- [Vaillant 789 thermostat, SMD PCB](https://github.com/The-BlackJack/vaillant-789-thermostat/tree/0a238078bbd2c32b7ad64ea541808fe56f7a8fc9/pcb) by The-BlackJack, [MIT](LICENSE-THERMO).
- [Development boards and licenses](../generalization/README.md#upstream-projects). File hashes are in the [source manifest](../../src/copperloop/real/placement.json). The split concerns solver development. Pretraining exposure is unknown.
