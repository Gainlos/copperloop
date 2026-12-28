# When should the placement solver switch strategies?

[中文说明](../zh.md) · [Frozen protocol](PROTOCOL.md) · [Measurements](summary.json) · [Statistics](statistics.json) · [Single-check trials](controls.json)

**A conservative switch recovered all three public starts lost by the v0.6.4 selector.** It passed 29/31, exactly the same tasks as fixed full recovery. Of 28 proposals to depart from full recovery, only two were accepted. Both came from RP2040. This evidence supports keeping the mode optional.

## Decision rule

[Commit a531082](https://github.com/Gainlos/copperloop/commit/a531082) fixed the [selector](../../src/copperloop/placement/selector.py) and main comparison before running the guarded trials. The developers had already examined the results for these four PCBs.

Each trial removes the entire target PCB from the [v0.6.3 evidence](../ablation/README.md) before ranking strategies. After a failure, the [v0.6.4 selector](../selection/README.md) proposes full recovery, latest anchor, no exit estimate or single branch. The selector uses the last observed state. A proposed change must pass two tests.

- **Expected gain.** Predicted utility must exceed full recovery by at least 0.02, the cost of one retry. Measured utility is the pass indicator plus the score divided by 500 minus 0.02 per retry. The comparison is with the fallback policy, even when another policy ranks second.
- **Support.** At least two of the three other boards must each have a historical state at Manhattan distance ≤ 0.5 and predict a positive gain for the proposed change. The radius uses the distance scale from the existing task weights. A board's vote uses its weighted estimate across tasks, with one vote per board. Ties abstain. Utilities, differences and distances are compared at six decimals.

These checks describe the strength of evidence. They have no calibration as probabilities of eventual success. If either check fails, the host restores the best measured anchor, pad exit estimates, independent restart and [original allocation](../recovery/README.md) for that retry. Otherwise the host uses the proposed policy with adaptive allocation. Direct proposals for full recovery retain adaptive allocation and count separately. New measurements can change the next decision.

All arms share two retry requests generated from the initial failure. The total beam width is 48 and KiCad checks one layout per retry. The solver stops at the first feasible score of at least 75 and retains the best measured result. The [fixed policies](../ablation/summary.json) and [unguarded selector](../selection/summary.json) supply the paired baselines. The study checks the input hashes and remeasures each starting state before running the guarded solver.

## Public starts

| Held-out PCB | Adaptive | Guarded | Fixed full | Guarded mean |
|---|---:|---:|---:|---:|
| FLIGHT | 8/8 | 8/8 | 8/8 | 87.655 |
| ORBIT | 12/14 | 13/14 | 13/14 | 90.078 |
| RP2040 | 3/5 | 5/5 | 5/5 | 89.879 |
| THERMO | 3/4 | 3/4 | 3/4 | 78.452 |
| All | 26/31 | **29/31** | 29/31 | 87.920 |

Mean score rose from 81.166 to 87.920, including zeroes for physical failures. Fixed full recovery averaged 87.870. The mean of the four board pass rates was 91.96% for both guarded and full recovery.

| Public start | First proposed change | Predicted gain | Support | Adaptive score | Guarded score |
|---|---|---:|---:|---:|---:|
| ORBIT-03S | Single branch | 0.002398 | 1/3 | 74.235 | 88.918 |
| RP2040-02C | Skip exit estimates | 0.013273 | 3/3 | 0 | 86.271 |
| RP2040-03C | Skip exit estimates | 0.013273 | 3/3 | 0 | 93.122 |

These were the only changes in public pass status. ORBIT-04S and THERMO-01S still missed the target at 73.703 and 70.630. The first decision rejected 23 changes, accepted two and received six direct proposals for full recovery. All three losses of the old adaptive solver against full recovery fell in the rejected group. That diagnostic compares complete prior trajectories. It cannot isolate the effect of the first action.

### Do both checks help?

The supplementary runs removed one check at a time on all 31 public starts. Each policy kept its own history after the shared starting point. Counts below cover all retries, including second decisions.

| Checks enabled | Passes | Mean | Accepted changes | Fallbacks | All retries |
|---|---:|---:|---:|---:|---:|
| Expected gain only | 29 | 87.8831 | 5 | 24 | 35 |
| Support only | 29 | 87.6390 | 8 | 22 | 37 |
| Both | 29 | 87.9204 | 2 | 26 | 34 |

On RP2040-02C and 03C, support alone allowed a first retry that scored zero. It rejected the next proposal and passed on retry two. Requiring both checks saved one retry on each of those starts. This sample shows no additional passes from combining the checks.

## Other failure sources

| Archived failure | Adaptive | Guarded | Fixed full | Single branch |
|---|---:|---:|---:|---:|
| Local solver | 35/42 | 40/42 | 38/42 | 37/42 |
| Model first attempt | 8/15 | 13/15 | 9/15 | 15/15 |

No switch away from full recovery was accepted in either group. The two extra local passes and four extra model passes over fixed full recovery all came from RP2040-02C. Their first fallback reached 66.811. The next decision proposed full recovery directly, using a 28/20 adaptive beam instead of the fixed 16/32, reaching 84.748. The single branch still led the model group.

The groups can overlap. The model data supplies initial failures only. No new model calls were used to propose layouts in this study. The four PCBs and repeated circuit families limit generalization. The probes check selected nets within a local placement task. Fresh boards are needed to test the thresholds.

## Reproduce

From the repository root, rebuild the self-contained Chinese report without KiCad or model credentials. Select a starting state to compare the original layout, retained baselines and each guarded retry. Dashed lines connect pad centers. The routing measurements come from KiCad probes.

```sh
uv sync --locked
uv run python docs/confidence/guard_study.py --report docs/confidence/summary.json
```

The offline audit reconstructs rankings, distances, votes, decisions, anchors, widths, grades, retained scores and matched baselines. It reads the two supplementary checks from `controls.json`. To regenerate the layouts and physical checks, use KiCad CLI 10 (tested on 10.0.8).

```sh
uv run copperloop bench fetch
uv run python docs/confidence/guard_study.py --replay docs/confidence/summary.json
uv run python docs/confidence/guard_study.py --controls --replay docs/confidence/controls.json
```

For new measurements use `--run` or `--controls --run` in place of `--replay PATH` or `--controls --replay PATH`. The two controls run in their own directories. PCB sources and licenses are listed in [v0.6.0](../generalization/README.md#upstream-projects) and [v0.6.3](../ablation/README.md#upstream-projects).

### Try one task

```sh
uv run copperloop place solve docs/calibration/tasks/RP2040-02C.json --guard
```

The normal MCP planner chooses its own first layout and retry requests, so its score can differ from the matched study. The host sends the next decision in tool feedback and saves the executed one in `result.json` under `attempts[].repair.selection`. Inspect `proposed`, `policy`, `fallback`, `widths` and `confidence.boards`. The flags `--guard`, `--select` and `--recover` select separate modes. Adding `--live --dsh` to the guarded command opts into a paid DeepSeek run.
