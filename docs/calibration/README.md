# Automatic placement tasks and difficulty calibration

[中文结果](../zh.md) · [Frozen protocol](PROTOCOL.md) · [Public tasks](tasks/) · [Calibration evidence](summary.json) · [DeepSeek decisions](models.json)

The generator reads the two [pinned projects](../generalization/README.md#upstream-projects), groups short front-side nets into anchored branches and places each selected group pair at a deterministic displaced start. Two preferences share each start. Their windows and scoring ranges are derived before solving. These boards now serve as development data.

[Commit 18a950c](https://github.com/Gainlos/copperloop/commit/18a950c) fixed the protocol before calibration. The original placement and six reference searches compete for a witness. The best must clear every hard check and score at least 75 again on a fresh copy. Only then are four local searches run to assign difficulty. Four opposite-preference recipes from STM32F4 get the same search budget. Neither pool receives the reference poses. Reports and solution archives contain answers. Give an agent only its individual task file.

| Generated tasks | Admitted | Local best of four passed | Transfer best of four passed |
|---|---:|---:|---:|
| RP2040 | 5/6 | 3/5 | 2/5 |
| ORBIT | 9/10 | 9/9 | 7/9 |
| Total | 14/16 | 12/14 | 9/14 |

Local and transfer best-of-four scores averaged 84.5435 and 73.4311. RP2040-01C lacked a passing witness. ORBIT-05C started at 87.555 and was excluded. The separate legacy audit admitted X3 and X4 only. X2 passed in v0.6.0, showing that bounded reference search can miss existing solutions. No old score changed.

| Local passes | Band | Tasks | DeepSeek Flash passes |
|---|---|---:|---:|
| 3–4 | Easy | 7 | 7 |
| 2 | Medium | 4 | 4 |
| 0–1 | Hard | 3 | 0 |

Each admitted new task received one independent live run with at most three submissions. The agent passed 11/14, with 21 measured submissions. [ORBIT-04S](ORBIT-04S-trace.json) illustrates the difference between a verified 78.188 witness and a 73.482 model result. The bands measure these particular local solver settings. The same four runs also supply the local comparison. With two boards, paired objectives and one model trial per task, these observations cannot estimate model success on new boards.

## Reproduce

From the repository root with KiCad CLI 10 installed (tested with 10.0.8), run

```sh
uv sync --locked
uv run copperloop bench fetch
uv run copperloop place calibrate --replay docs/calibration/summary.json
uv run python docs/calibration/replay_agent.py
```

The first replay regenerates every task and compares the full calibration archive. The second executes the saved model goals and checks all measured plans and retained scores without model access. The HTML report produced by calibration covers reference and solver trials. Model evidence is a separate experiment.

```sh
uv run copperloop place calibrate --board orbit --limit 2 --seed 62
uv run copperloop place solve docs/calibration/tasks/ORBIT-04S.json
```

Calibration writes public JSON under the printed workspace's `tasks/`, with private measurements in sibling directories. The limit counts branch pairs per board before filtering. Each selected board also runs its two legacy controls. The solver defaults to a deterministic MCP policy. Append `--plan path/to/plan.json` to grade a placement in the same format as the public start, or `--live` to authorize one paid model trial. Use `--dsh` with `--live` for local DeepSeek credentials. A score below threshold is a recorded result. Inspect `passed` in result.json.
