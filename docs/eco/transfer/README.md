# E11 and E12 · Transfer of a frozen search policy

[Chinese notes](../../zh.md) · [E10 development study](../search/README.md) · [Archive](summary.json) · [Statistics](statistics.json)

DeepSeek Flash solved all eight sessions on two other boards. With the same start,
a deterministic solver made **the same subsequent proposals in all eight pairs**.
There was no opportunity to observe an advantage for either continuation in these
runs. Two standalone solver controls on ORBIT stopped before submitting anything.

![Board comparison with live results, paired continuations and deterministic controls](report.png)

## What was fixed

We reused the two target [work orders](../paired/README.md) from v0.7.5 and the
v0.7.6 E10 policy. These boards have appeared in prior studies. Only E10 was used
to develop this geometric search. The saved design records the actual adaptive
prompt, full work orders, budgets and seven file checksums. The solver, tool
definitions, prompts, work orders, router adapter and grader match the
[v0.7.6 snapshot](https://github.com/Gainlos/copperloop/tree/a04c51ac89e9dccf36a9bbe568bed3572d403995/src/copperloop/eco/paired).
No E10 solution or cross-board memory was supplied.

A session can inspect one board and probe up to six placements in one batch.
Every submission starts from the same pinned project, consumes one of four slots
and stops the run on success. A failed placement or route also costs a slot.
Only actual submissions reach the physical router. The model had seven requests
and six successful tool calls, with the same 32,000-token and 150-second caps.

| Target | Agent first → final | Solver after first proposal | Standalone solver | Different starts |
|---|---:|---:|---:|---:|
| E11 · FLIGHT USB | 1/4 → 4/4 | 4/4 | 3/3 | 2 |
| E12 · ORBIT LEDs | 0/4 → 4/4 | 4/4 | 1/3 | 3 |

The agent chose a search preference, then made every submission. For each model
session with a first submission, the offline worker saw only the same board, search
preference and first proposal. It repeated the probe and first attempt, then followed
the solver's updates with at most three attempts left. The runner checks identical
probe results and first measurements. A missing first proposal remains a model
failure and is counted as unpaired. The standalone solver used A, B and neutral
preferences once each, with no model.

## How the boards differed

- On FLIGHT, three runs started with the same positions and priority. Net 2
  could not be routed after net 4. Promoting net 2 while keeping both component
  locations fixed led to three passes on the next proposal.
- On ORBIT, the six proposed placements all had conflicts when the solver reserved
  extra length for either A or B. The deterministic policy selects the first clear
  pair. With none available it returned `NoSubmission` twice. Both failures are
  in the denominator. Neutral search passed in one attempt.
- All four ORBIT agent sessions started with a placement conflict. That produced
  actionable feedback and the solver could then propose unprobed locations. Another
  placement failed before the third proposal passed. The agent followed all eight
  updates on ORBIT and all three on FLIGHT.

The [paired results](statistics.json) distinguish passes on both paths, rescues,
regressions and failures on both paths. The eight model sessions consumed 80,429
tokens and submitted 19 proposals. The 19 paired proposals and five standalone
proposals are offline controls. There are 43 proposal records, 20 board grades
and only ten distinct board-specific proposals. The effective diversity is small.
This tests geometry and decision policies on two work orders, without electrical
qualification or a claim about general PCB performance.

## Reproduce

Run from the repository root with Python 3.11+ and uv. The report recomputes the
policy decisions and metrics without running a model or KiCad. Open the generated
`index.html` and follow a board link to inspect every session, including empty
submissions. Keep the board subdirectories with the overview.

```sh
uv sync --locked
uv run copperloop eco report docs/eco/transfer/summary.json

# KiCad CLI 10.0.8 for physical replay and deterministic controls
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/transfer/summary.json
uv run copperloop eco transfer --jobs 3
```

Pass `--case E11` or `--case E12` to run just one target. The following command
uses billable DeepSeek calls. Set `DEEPSEEK_API_KEY` or append `--dsh` to read
the local dsh configuration.

```sh
uv run copperloop eco transfer --live --repeats 4 --jobs 3
```

The runner writes `primary.json` before offline continuations and `summary.json`
after them. A session error returns status 1 after saving the results. This includes
the two expected empty ORBIT controls in the default offline run. Report and replay
return zero on a successful audit. Replay also verifies the observations,
placement probes, proposals, routing failures and grades on the actual boards.
