# Choosing a repair policy and allocating search effort

[中文结果](../zh.md) · [Frozen protocol](PROTOCOL.md) · [Matched trials](summary.json) · [Statistics](statistics.json) · [Post-hoc controls](controls.json)

**The selector passed 26 of 31 public starts.** Full recovery passed 29. The selector underperformed on three specific starts and gained no passes against full recovery. The new `--select` flag is opt-in. Neither the default solver nor `--recover` changes its policy.

## Matched results

Each row uses the same 31 failed public layouts and two precomputed retry requests per task. The mean includes zeroes for hard failures. The board macro rate gives each PCB equal weight despite different task counts.

| Policy | Passes | Mean of board rates | Mean score |
|---|---:|---:|---:|
| Adaptive selection and allocation | 26/31 | 80.18% | 81.17 |
| Best fixed training policy per fold | 27/31 | 86.43% | 80.80 |
| Full recovery | 29/31 | 91.96% | 87.87 |
| Single branch | 29/31 | 96.43% | 86.81 |
| Original solver | 27/31 | 81.96% | 80.97 |

| Held-out board | Adaptive passes | Adaptive mean | Fixed policy chosen on the other boards |
|---|---:|---:|---|
| FLIGHT | 8/8 | 85.887 | Single |
| ORBIT | 12/14 | 89.029 | Single |
| RP2040 | 3/5 | 53.769 | No access |
| THERMO | 3/4 | 78.452 | Single |

The [v0.6.3 archive](../ablation/README.md) also supplies two secondary groups. All three groups can overlap. The model group uses only the failed first attempt of each distinct archived model layout. Retries follow the common goal sequence. This study made no paid model requests.

| Failure source | Adaptive | Fixed per fold | Full | Single | Original |
|---|---:|---:|---:|---:|---:|
| Local calibration search | 35/42 | 31/42 | 38/42 | 37/42 | 36/42 |
| Model first attempt | 8/15 | 8/15 | 9/15 | 15/15 | 8/15 |

## Decisions and limitations

[Commit e10d24d](https://github.com/Gainlos/copperloop/commit/e10d24d) fixed the primary comparison. One fold holds out every task on one PCB, including both preferences and all failure sources. The [packaged examples](../../src/copperloop/placement/selector.json) are regenerated from v0.6.3 to check provenance. They contain anonymous feature vectors and four measured utilities, grouped by board and task. Before scoring, the [selector](../../src/copperloop/placement/selector.py) removes the target board. The PCB identifier determines the exclusion only. There is no automatic fallback to training on that PCB.

Each training layout contributes an outcome for full, latest-anchor, no-access and single-branch recovery. Utility is the pass indicator plus score divided by 500 minus 0.02 per retry. The fixed policy maximizes average utility, averaging within each task first and then weighting boards equally. Adaptive selection uses the most recent failure's objective, feasibility, fault categories, score, component count and link count. Each task contributes its nearest example in Manhattan distance, averaging exact ties. Within a board the weight is `1 / (0.5 + distance)²`. Boards retain equal weights. Ties after rounding utilities to six decimals follow the order above.

| First applicable condition | Guided repair | Restart |
|---|---:|---:|
| Single branch chosen | 48 | 0 |
| Feasible and within six points of 75 | 36 | 12 |
| Last retry with no score improvement | 20 | 28 |
| Blocked or overlong route | 32 | 16 |
| Otherwise | 28 | 20 |

All branches share a beam width of 48. One layout per retry is measured by KiCad. A pass requires every physical check and at least 75 points. The best measured result is retained. A change in beam width can change a proposal even when the same branch wins.

The main run recorded 113 retries across 88 starting states. The policy switched between retries on three starts. On FLIGHT-04C S00, a single branch scored 67.068. The second request used full recovery at 28/20 and reached 76.740. On ORBIT-03S S00, the selector stayed with a single branch and reached 74.235. Full recovery reached 88.918. On RP2040-02C and RP2040-03C it disabled exit estimates and scored zero on both. These cases account for the entire three-pass difference.

### Exploratory budget check

After observing the primary results, we ran two additional controls on all 31 public starts, with the fixed instructions and verification unchanged. The original allocation in the table is the existing v0.6.2 schedule for the chosen policy, including width 48 for single-branch search.

| Policy choice | Allocation | Passes | Mean |
|---|---|---:|---:|
| Full | Existing | 29/31 | 87.8703 |
| Full | Adaptive | 29/31 | 87.9282 |
| Adaptive | Existing | 26/31 | 81.1535 |
| Adaptive | Adaptive | 26/31 | 81.1663 |

Changing the allocation alone changed scores but no pass labels for either policy choice. This isolates the pass difference to the selection decisions on this sample. All four boards had already been examined during development. Holding out the training records does not remove prior developer knowledge. Related tasks reuse components and local probes cover only the selected nets. Fresh PCBs would be needed to test a revised policy.

## Reproduce

Run from the repository root. Generate the interactive report with no KiCad or model credentials.

```sh
uv sync --locked
uv run python docs/selection/study.py --report docs/selection/summary.json
```

The offline audit checks the input archive, board assignments, features, policy ranking, budgets, anchor, measured grades, paired baselines and retained results. Replaying with KiCad also regenerates the layouts and physical probes. The report reads the two supplementary controls from the published `controls.json`. To reproduce both archives with KiCad CLI 10 (tested on 10.0.8), run

```sh
uv run copperloop bench fetch
uv run python docs/selection/study.py --replay docs/selection/summary.json
uv run python docs/selection/controls.py --replay docs/selection/controls.json
```

To generate a new study use `study.py --run`. To try the selector on a single supported public task use

```sh
uv run copperloop place solve docs/calibration/tasks/RP2040-02C.json --select
```

The single-task command uses the ordinary deterministic MCP planner until its first failure. Inspect `attempts[].repair.selection` in `result.json` for the selected policy, features, estimates and widths. This example exposes a failed retry. Single-task goals can differ from the controlled requests. Adding `--live --dsh` opts into a paid DeepSeek run. The host always owns the policy and budget decisions.

Board sources and licenses are listed in [v0.6.0](../generalization/README.md#upstream-projects) and [v0.6.3](../ablation/README.md#upstream-projects).
