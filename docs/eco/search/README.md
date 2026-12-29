# E10 · Who should choose the next move?

[Try E10 first](../paired/E10.md) · [Chinese notes](../../zh.md) · [Measurements](summary.json) · [Statistics](statistics.json)

DeepSeek Flash and a geometric solver passed the original RP2040 work order on
submission three. In that run the two channels measured **13.522399 mm** and
**14.433669 mm**. Their difference was **0.911270 mm**. The independent grader
awarded **87.228 points**, with zero DRC errors and zero opens.

![Select a proposal to compare the board, feedback, probe results and two continuations of the same start](report.png)

## One problem, four submissions

The [original task and limits](../paired/README.md), pinned PCB, public observation,
[router](../../../src/copperloop/eco/paired/engine.py) and
[artifact grader](../../../src/copperloop/eco/paired/verifier.py) are unchanged.
Both resistors must move. Four editable nets compete for space around two fixture
slots. Each channel must stay within 14.5 mm, including the locked runs. Their
absolute difference must stay within 1 mm. Every hard gate still applies.

Every session can inspect the board once, check at most six pairs in **one** placement
probe, then submit at most four complete plans. Every submission starts on a fresh
copy. Placement conflicts and routing failures consume slots, and a pass closes the
session. Physical routing and grading are available only through submission. Invalid
tool calls can consume model requests. The limits remain seven requests, six successful
tool calls, 32,000 tokens and a 150-second session timeout.

## Live experiment

The [study runner](../../../src/copperloop/eco/paired/study.py) recorded the inputs,
prompts and schedule before launching 12 fresh DeepSeek Flash sessions. Thinking
was disabled. Each arm ran four times with a rotating launch order and three workers.
Execution can overlap. The baseline retains the original independent prompt.

| Agent condition | First pass | Final pass | Submissions | Boards graded | Placement failures | No path | Request cap |
|---|---:|---:|---:|---:|---:|---:|---:|
| Independent | 0/4 | 0/4 | 16 | 3 | 10 | 3 | 3 |
| Initial shortlist | 0/4 | 2/4 | 14 | 12 | 2 | 0 | 0 |
| Updated suggestions | 0/4 | 1/4 | 15 | 14 | 1 | 0 | 1 |

All four sessions that hit the request cap had made four submissions. All failed
and remain in the denominator. A session succeeds if any submitted board passes.
The live command exits with status 1 when it records a session error and saves
partial evidence.

The biggest difference here was how often a submitted plan reached board grading.
Only three independent proposals got that far. The two search arms produced 26
graded boards out of 29 submissions. Generating a board still leaves the length
constraints to satisfy. The model followed **4 of 11** updated suggestions exactly,
including both updates in its winning session. We counted a match only when the
next proposal had the same two offsets and net order.

The initial shortlist arm produced two different passing plans. Both passed on
attempt three. One used an offset combination and priority absent from that session's
initial suggestions. The agent retains the full proposal schema in both search arms.
With four trials per condition on one board we cannot establish a reliable advantage
for one feedback policy.

## What the geometric solver can see

The [search code](../../../src/copperloop/eco/paired/search.py) uses the public
observation plus the placement probe and feedback earned so far. It has no board
reader, A* calls, KiCad access, reference solution or grade lookup. The existing
E10 calibration solution was known during development. The search policy was
developed and debugged on E10, so this is an in-task result.

1. Enumerate 288 nonzero offsets per resistor. Filter against the window, fixture
   rectangles and distance to fixed endpoints. That leaves 173 offsets for each
   resistor, or 29,929 pairs. Reject overlapping courtyards and retain at least
   half of the original separation projected onto the center-to-center axis.
   **21,382** pairs survive this heuristic. These counts describe a cheap geometric
   screen. The full obstacle map remains with the host.
2. Interpolate between octile and Manhattan distances. Add a detour estimate for
   a slot crossing the travel corridor and include the original locked lengths.
   The agent can reserve extra length for either channel or use a neutral search.
   Ranking considers estimated limit violations, imbalance, exposure to fixtures
   and movement. Six spatially distinct candidates share the one probe. The
   suggested priority sorts editable spans from longest to shortest.
3. In the adaptive condition, after a measured failure update each channel's bias
   using the median observed length residual. Prefer untried placements that passed
   the probe. An extrapolation is marked unprobed. Remember which component hit
   fixed obstacles. On a routing conflict, promote the blocked net if that creates
   a new proposal. A failure with no identified blocker prompts a position change.
4. The [MCP tools](../../../src/copperloop/eco/paired/server.py) expose the
   suggestions, and the [agent](../../../src/copperloop/eco/paired/planner.py)
   explicitly submits every move. In the initial shortlist condition it receives
   the original physical feedback after each attempt without new recommendations.

Estimates can be quite wrong. In adaptive round one the initial estimates for two
different placements both implied only about 0.023 mm of mismatch. Their measured
differences were 1.731 and 0.911 mm. Testing the geometry matters even when two
proxy scores tie.

## Offline controls

**Solver alone.** Each of three preferences (A, B, neutral) ran once through the
same MCP transport with a deterministic policy. It takes the first clear candidate
then follows each update. All three reached the same solution on the third attempt.
These are deterministic controls. They use zero model tokens.

**Solver after the agent's first move.** After inspecting the live results, we added
a paired diagnostic. It copies only the search preference and first proposal from
each adaptive session. The worker recomputes the probe and first board from scratch,
spends slot one on that board, and lets the solver choose up to three more proposals.
It cannot see later model choices or measurements. The archive checks the paired
probe and first trial against the original.

| Adaptive round | First difference (mm) | Agent continues | Solver continues |
|---|---:|---|---|
| 1 | 1.997057 | Passed on 3 | Passed on 3 |
| 2 | 1.614214 | Failed after 4 | Passed on 3 |
| 3 | 1.614214 | Failed after 4 | Passed on 3 |
| 4 | 1.997057 | Failed after 4 | Passed on 3 |

The four paired runs share just two first proposals and three preference/first-proposal
combinations. They converge to the same board decision. The **4/4** result is a
post-hoc replay on these starts and stays separate from the live model pass rate.

## Reproduce

From the repository root, use Python 3.11+ and uv. The first two commands need
neither KiCad nor model credentials. Physical runs were verified with KiCad CLI 10.0.8.

```sh
uv sync --locked
uv run copperloop eco report docs/eco/search/summary.json

# Cache source projects, run only the three deterministic controls, then replay the archive.
uv run copperloop bench fetch
uv run copperloop eco cooperate --case E10
uv run copperloop eco replay docs/eco/search/summary.json
```

The offline report recomputes shortlists, advice, budgets and metrics. Physical replay
also rebuilds the starting observation, recomputes the probes, and measures each
distinct decision. The archive contains **66 records** across 45 live proposals,
nine solver controls and 12 paired proposals. There are 32 distinct decisions and
50 records with fully graded boards. Layout and routing failures account for the
other 16. Replay reuses identical measurements after checking the entire proposal.

The next command makes billable calls. Supply `DEEPSEEK_API_KEY` or append `--dsh`
to read local dsh credentials. Run the handoff command on the new live summary.
Replace `LIVE_DIR` with the workspace printed by the first command.

```sh
uv run copperloop eco cooperate --case E10 --live --repeats 4 --jobs 3
uv run copperloop eco handoff LIVE_DIR/summary.json
```

The handoff workspace contains the combined summary and the newly generated
offline board files. Original sessions stay in the live workspace. To verify a
saved submission separately, run `uv run copperloop eco grade --case E10 --board submission.kicad_pcb`.
The geometry checks do not certify USB signal integrity.
