# Does detailed feedback help a PCB agent?

[中文说明](../../zh.md) · [Work orders and scoring](../README.md) · [Session evidence](summary.json) · [Statistics](statistics.json) · [Skill text](../../../src/copperloop/eco/eco_skill.md)

DeepSeek Flash completed **32 of 36 sessions with detailed feedback alone**. The combination of feedback and a checklist completed 31. The gap between the two was one session. Both conditions with detailed feedback finished ahead of their counterparts with only a verdict and remaining budget.

![Four-arm study with the first review request and eventual correction on E09](report.png)

## What changed

Each of nine simulated ECO orders on three pinned, routed PCBs was run four times per condition. Every order and repetition contains all four conditions. The launch queue rotates their order to balance the four positions. The live run used four workers and 144 fresh conversations. Sessions did not share model messages, feedback or edited boards.

| Condition | Skill | Returned on each submission |
|---|---|---|
| Base | No | Pass status and submissions left |
| Feedback | No | Base fields plus diagnostics |
| Skill | Yes | Pass status and submissions left |
| Both | Yes | Base fields plus diagnostics |

The [runner](../../../src/copperloop/eco/study.py) appends the same static checklist to the common instructions in both Skill conditions. It covers frozen traces, the geometry of a straight extension, route order and handling failed checks. It contains no task IDs, target net names or reference solutions. The checklist is always loaded in those conditions. Retrieval is outside this experiment.

The model first inspects the board through MCP, then chooses how to treat each net or whether to request review. A* finds the paths. Every submission starts from the original board. All arms have the same limits of three submissions, seven model requests, six tool calls and 18,000 tokens per session. A passing submission stops further edits. Failed edits consume budget. Detailed feedback reports a build issue or failed checks, disconnected nets, errors, opens, outside-fill change and score. The grader runs even when those measurements are withheld. The [archive checker](../../../src/copperloop/eco/study_report.py) validates the returned fields against each grade and condition.

## What happened

| Condition | First pass | Final pass | Repairs + reviews | Rejected / requested reviews | Tokens / session | Tokens / pass |
|---|---:|---:|---:|---:|---:|---:|
| Base | 12/36 | 26/36 | 18 + 8 | 4/12 | 5,642 | 7,811 |
| Feedback | 14/36 | 32/36 | 24 + 8 | 4/12 | 6,005 | 6,756 |
| Skill | 14/36 | 24/36 | 19 + 5 | 4/9 | 6,838 | 10,257 |
| Both | 10/36 | 31/36 | 23 + 8 | 3/11 | 7,075 | 8,216 |

Tokens per pass divides the group's full input and output volume, including failures, by its number of accepted sessions. A justified review counts as a pass. These volumes include the shorter sessions caused by early stopping. They do not measure a provider bill.

- **Feedback contrast.** Within the no-Skill pair, detailed feedback gained eight passes and lost two on matched order/repetition pairs. Within the Skill pair it gained nine and lost two. Pooled pass counts were 63/72 with diagnostics and 50/72 without them, a difference of **+18.1 percentage points**.
- **Skill contrast.** The checklist conditions passed 55/72, compared with 58/72 without the checklist, a difference of **−4.2 points**. Adding the checklist to detailed feedback cost 1,070 additional tokens per session on average. The combined arm nevertheless passed all four repeats on seven orders, compared with six for feedback alone.
- **Review errors.** All 15 rejected review requests were first submissions on E09. The frozen pad still touched its old trace. Nine of those sessions subsequently passed. The combined arm kept the frozen net intact and ultimately passed E09 in all four rounds. The Skill-only arm failed all four.
- **Decision stability.** Each condition has 54 same-order pairs of first submissions. The combined arm chose matching actions in 25 pairs, but both submissions failed in 22 of those 25. The comparison includes the review net and preserves edit order when two nets are rerouted sequentially. Repeated actions can reproduce errors.

There were 600 model requests, 432 completed tool calls, 848,739 input tokens and 71,386 output tokens. The local tool traces also recorded 24 retries before acceptance by the tool interface (3 Base, 9 Feedback, 6 Skill, 6 Both). These are outside the measured submission count. Of 288 submissions, 88 could not produce a board and 200 were physically graded using KiCad CLI 10.0.8. No session ended with an execution error. Replay remeasured 72 distinct order/decision combinations and checked every occurrence against the reconstructed result.

### Limits

These are independent model samples paired by order and repetition, without a shared sampling seed. The first submission cannot be influenced by grader feedback. Its pass count already differs by condition. The final contrasts include that sampling variation. Several orders use the same geometry, and the four repetitions reuse the same boards. Treat the results as descriptive evidence on this suite. They do not establish a general model ranking or isolate a precise causal effect.

## Reproduce

From the repository root, first install the locked environment and rebuild the dashboard. Switch the matrix between first and final submissions. Select a cell, a repetition, then expand an attempt to see the actual tool reply alongside the checks available to the evaluator.

```sh
uv sync --locked
uv run copperloop eco report docs/eco/study/summary.json
```

To physically replay the archive with KiCad CLI 10, fetch the pinned sources once. Replay checks the task observations and deduplicates only identical ordered decisions on the same starting project. Each fresh decision is graded once and compared with every matching record. Token counts and timing are historical. Neither report nor replay calls a model.

```sh
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/study/summary.json
```

For a new **billable** experiment, use `DEEPSEEK_API_KEY` or add `--dsh` for local dsh credentials. The published run was launched from dsh headless. CopperLoop used Pydantic AI, its own MCP tools and the official DeepSeek provider in all four conditions. The budget and token totals cover the benchmark sessions only.

```sh
uv run copperloop eco study --model deepseek:deepseek-flash --repeats 4 --jobs 4 --dsh
```

Omit `--dsh` to use the environment variable. Repeat `--case` for a subset. The default is four repetitions and two workers. A fresh output directory holds the design, per-session traces, board copies, DRC reports, archive, statistics and dashboard. The study returns zero when all sessions ran without execution errors, even when some decisions failed their checks. A recorded execution error returns one. Invalid input or setup errors return two.
