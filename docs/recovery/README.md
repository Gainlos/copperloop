# Can a placement agent recover after its first failure?

[中文结果](../zh.md) · [Protocol](PROTOCOL.md) · [Run order and task hashes](protocol.json) · [Trial records](summary.json) · [Statistics by task](statistics.json)

DeepSeek Flash ran 28 paired comparisons on 19 public placement tasks. In each trial the agent could submit up to three layouts, stopping at 75 points with all hard checks passed. The original policy and recovery policy used independent conversations, identical first-turn instructions and the same KiCad 10.0.8 checks. Across both policies we recorded **56 trials, 81 submissions and zero runtime errors**.

| Sample | Passes, original → recovery | Mean score | Submissions | Tokens |
|---|---:|---:|---:|---:|
| Three difficult development tasks × four blocks | 8/12 → 12/12 | 68.7433 → 81.3281 | 23 → 23 | 106,044 → 107,553 |
| Original regression, first block only | 14/14 → 14/14 | 91.0671 → 87.4724 | 15 → 19 | 75,708 → 90,129 |
| Additional ORBIT tasks | 5/5 → 5/5 | 89.4694 → 92.0492 | 5 → 5 | 26,431 → 25,883 |

Three blocks appear in both of the first two rows. Recovery stays opt-in. On the full regression both policies passed every task, and the original policy retained a higher average score with fewer submissions.

## Inspect a failure

On RP2040-03C, block 3, the first proposals were identical. The USB_D+ route measured 14.485 mm against a 9.5 mm limit. The [original agent](RP2040-03C-R03-baseline.json) reached 44.183 on its second attempt and lost connectivity on its third. It kept the second layout. The [recovery agent](RP2040-03C-R03-recovery.json) reached 81.193 on its second attempt. Both agents reached the hard gates on their second attempts. The latter layout reduced the bounding area from 63.43 to 28.44 mm² while using 8.72 instead of 6.71 mm of trial wire, a useful trade on this compactness task.

In block 4, recovery first hit the USB_D+ length limit, then left Net-(D1-A) disconnected. It returned to the first layout as its search anchor and scored 81.193 on the last attempt. This was the only live backtrack. The original agent scored 92.109 in this block.

| Development task | Original passes | Recovery passes |
|---|---:|---:|
| RP2040-02C | 1/4 | 4/4 |
| RP2040-03C | 3/4 | 4/4 |
| ORBIT-04S | 4/4 | 4/4 |

The original policy passed six difficult trials on the first attempt and rescued two of six failures. Recovery passed three on the first attempt and rescued nine of nine failures. **Only two pairs started with identical failed layouts.** They ended with one original pass and two recovery passes. Independent model sampling and the small, overlapping task set limit causal claims. The previous [single-run calibration](../calibration/README.md) saw no model passes on these three tasks. Its failures informed development and were excluded from these counts.

## How retries work

The [recovery policy](../../src/copperloop/placement/repair.py) and [evaluation split](PROTOCOL.md) were fixed at [e945c47](https://github.com/Gainlos/copperloop/commit/e945c47). The agent chooses objectives, coefficients and priority. The host chooses search scope and allocates the beam after each failure.

1. Rank measured attempts by feasibility, score and legality. For tied failures prefer fewer blocked nets, then fewer faults. Keep the record of routing risk across the whole trial.
2. Within six points of passing, search locally around the best feasible placement. Otherwise search globally, prioritizing implicated components and estimating how tracks can leave fixed pads from public geometry.
3. Split a total beam width of 48 with an independent restart. Local repair gets 32 then 20 slots. Global repair gets 28 then 16. Each branch may nominate up to three fresh layouts. Rank them by span violations and a geometry estimate that accounts for pad access.
4. Submit only one layout to the existing verifier. Estimates never contribute to the measured grade. Preserve the best measured result even if the last attempt regresses.

Of 13 recovery submissions after initial failures, 12 used global repair and one used local refinement. No independent restart won selection. The results do not isolate the effect of splitting the beam. A useful follow-up is to compare repair alone against the split beam from identical failed states. Equal submission limits and beam widths still allow different search work, tokens and runtime.

[Commit d97418a](https://github.com/Gainlos/copperloop/commit/d97418a) fixed the schedule and five [additional tasks](tasks/) before live evaluation. The [extended ORBIT calibration](extension.json) uses the original generator with seed 61 and eight pairs. Of six new tasks, ORBIT-08S was excluded because its start already scored 79.829. Both policies passed all five admitted tasks on their first attempts. These tasks reuse the same board and can share components. The measurements cover local placement and selected probe nets on two [pinned projects](../generalization/README.md#upstream-projects).

## Reproduce from the repository root

Preview the schedule and build a self-contained HTML comparison without KiCad or a model key. Open the printed report path. Select a group, block and submission to compare geometry, faults and branch allocation.

```sh
uv sync --locked
uv run python docs/recovery/experiment.py
uv run python docs/recovery/experiment.py --report docs/recovery/summary.json
```

The report checks public task hashes, pairing, submitted plans, recorded measurements, scores, anchor decisions, branch budgets and candidate ranking. For physical verification, put KiCad CLI 10 on PATH, fetch pinned sources and replay the saved goals. This recreates placements and routing probes without model access. It compares all 56 compact trial records. Timing, usage and model errors are copied from the archive. The optional last command verifies the extended calibration separately.

```sh
uv run copperloop bench fetch
uv run python docs/recovery/experiment.py --replay docs/recovery/summary.json
uv run copperloop place calibrate --replay docs/recovery/extension.json
```

Try a single deterministic MCP run, then inspect the printed workspace's `result.json`. Omit `--recover` for the original policy. The fixed-plan grading path does not permit recovery.

```sh
uv run copperloop place solve docs/calibration/tasks/RP2040-02C.json --recover
```

Appending `--live --dsh` to the single-task command authorizes one paid DeepSeek trial using local credentials. Running `uv run python docs/recovery/experiment.py --live --dsh` authorizes all 56 new trials. Results may change with sampling or provider updates. Give the solver only the individual task. Archives, traces and reports contain solutions.
