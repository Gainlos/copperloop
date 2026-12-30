# CopperLoop

**A PCB agent that can change its plan after KiCad grades its work.** DeepSeek calls
tools over MCP, KiCad refills a fresh board copy, and an independent Python verifier
returns the measurements to the same agent. [中文说明](docs/zh.md) ·
[Open planning](docs/planning/README.md) · [Real KiCad projects](docs/real/README.md) · [Tool trace](docs/example-trace.json) · [Measured result](docs/example-result.json) · [v0.3 benchmark](docs/benchmark/README.md)

On the example PCB, both sides pass the design rule check (DRC). Only the back meets
a 90% ground-fill target. In a live run, DeepSeek tried the front, received **81.67%**
and a failed coverage check, then selected the back and reached **96.48%**. The original
routing stayed intact.

![Original PCB, first attempt below the 90% target, and second attempt passing all five checks](docs/report.png)

## v0.8.1 · Can a simple grid match the agent?

On eight known layouts, a 1 mm grid planner and the recorded DeepSeek first
answers both passed 8/8. Straight traces passed just 1/8 despite zero DRC
errors and opens. The full-credit routes still differ in length, turns and
edge clearance. These are replayed regression cases with no new model calls.

[Calibration and results](docs/return-path/calibration/README.md) · [Compare routes](docs/return-path/calibration/panel.png) · [KiCad CI](docs/return-path/ci.md)

```sh
# Offline comparison, no KiCad or model required
uv run copperloop return-path calibrate docs/return-path/summary.json --check docs/return-path/calibration/result.json
# Rebuild all 24 submissions with KiCad 10.0.8
uv run copperloop return-path calibrate docs/return-path/summary.json
```

## v0.8.0 · Is there a continuous ground plane under the trace?

All 16 equal-length controls passed KiCad DRC and connectivity. Only eight
met the geometric return-path rule. DeepSeek Flash routed all eight
two-layer coupons on its first submission in a single run. On a separate
thermostat PCB, a previously passing ECO increased the unsupported length
of /OPTO_A outside the pads from 0.0005 to 1.1277 mm.

[Method and limitations](docs/return-path/README.md) · [Paired controls](docs/return-path/report.png) · [Thermostat comparison](docs/return-path/thermo.png) · [Measurements](docs/return-path/summary.json)

```sh
uv run copperloop return-path report docs/return-path/summary.json
uv run copperloop return-path replay docs/return-path/summary.json
```

## v0.7.27 · Size the last move from fixture geometry

On the four known rectangles the adaptive move passes 76/76 starts,
up from 58/76 at the same submission cost. All 18 recoveries share one
solution on the narrower R6 fixture. Transfer to new boards remains open.

[Experiment](docs/eco/transverse/README.md) · [Paired replay](docs/eco/transverse/report.png) · [Statistics](docs/eco/transverse/statistics.json)

## v0.7.26 · Test rectangular fixture clearances

Changing one edge at a time lifts the frozen comparison from 45/76 to
58/76 passes. All 13 recoveries occur after increasing R1 fixture height.
A narrower R6 fixture leaves 18 shared failures. A three-step horizontal
move clears it, but the perpendicular move needs at least four steps.

[Experiment](docs/eco/aspect/README.md) · [Paired replay](docs/eco/aspect/report.png) · [Statistics](docs/eco/aspect/statistics.json)

## v0.7.25 · Change direction on the last submission

When a joint move transfers a collision to the other component, try a
perpendicular move of the same distance. This recovers 13 known failures.
On four new fixture combinations both policies pass 76/76 without using
the new branch. The added rule has yet to show a gain on unseen geometry.

[Experiment](docs/eco/redirect/README.md) · [Paired replay](docs/eco/redirect/report.png) · [Statistics](docs/eco/redirect/statistics.json)

## v0.7.24 · Vary both fixture sizes independently

The frozen fallback passes 63/76 starts against 4/76 for the bilateral rule.
All 13 remaining failures occur with the smaller R1 fixture and the larger R6
fixture. Swapping the sizes recovers all 19 starts on this same thermostat PCB.

[Experiment](docs/eco/sizes/README.md) · [Paired replay](docs/eco/sizes/report.png) · [Statistics](docs/eco/sizes/statistics.json)

## v0.7.23 · Try a joint move after two one-sided failures

When a mover changes position but hits the same neighbour and clearance
problem twice, a joint translation can recover the layout. Development
starts passed rose from 77/95 to 95/95. All 18 recoveries use the same
proposal on E14. The earlier four boards keep their submission sequences.

[Experiment](docs/eco/persistence/README.md) · [Paired replay](docs/eco/persistence/report.png) · [Statistics](docs/eco/persistence/statistics.json)

## v0.7.22 · The collision guard fails on a held-out thermostat PCB

A fifth board reverses the earlier result. Repeated-contact translation passes
19/19 starts. Requiring both movers to collide passes only 1/19. The 112
submissions reduce to seven distinct proposals, including two successful ones.
Both policies and the four-submission limit were frozen before measuring.

[Experiment](docs/eco/thermo/README.md) · [Paired replay](docs/eco/thermo/report.png) · [Statistics](docs/eco/thermo/statistics.json)

## v0.7.21 · Check the four boards in parallel

Offline report generation fell from 53.02 s to 29.17 s median on one machine.
All six runs produced byte-identical HTML and statistics. The independent
KiCad replay and the four-submission budget are unchanged.

[Method and CPU cost](docs/eco/audit/README.md) · [Raw timings](docs/eco/audit/timings.json)

## v0.7.20 · Label or position?

Reversing position alone changed 6/18 choices. Relabeling the same positions
changed 2/18. Two cards consistently followed the second position, none a fixed
letter. This small four-presentation pilot reuses one earlier round.

[Experiment](docs/eco/factorial/README.md) · [Paired replay](docs/eco/factorial/report.png) · [Statistics](docs/eco/factorial/statistics.json)

## v0.7.19 · Repeated choices with both presentations

The same nine anonymous decisions were tested three times per order. Repeated
answers disagreed in 2/54 same-order comparisons and 42/81 across orders.
Four cards always selected Y. Label and position are still confounded.

[Experiment](docs/eco/consistency/README.md) · [Paired replay](docs/eco/consistency/report.png) · [Statistics](docs/eco/consistency/statistics.json)

## v0.7.18 · DeepSeek chooses a recovery policy

Swapping X and Y changed four of nine distinct model choices. Selected paths
passed 62 or 73 of 76 starts. Deferring disagreements to the geometric rule
matched the rule alone at 76. These are real decisions on frozen continuations.

[Experiment](docs/eco/referee/README.md) · [Paired replay](docs/eco/referee/report.png) · [Statistics](docs/eco/referee/statistics.json)

## v0.7.17 · Both movers must hit fixed neighbours

A guard on the most recent placement failure keeps the 19 MIDI successes and
recovers all 15 earlier regressions. Both arms used 221 submissions. The
76/76 result covers four development boards with repeated starting conditions.

[Experiment](docs/eco/bilateral/README.md) · [Paired replay](docs/eco/bilateral/report.png) · [Statistics](docs/eco/bilateral/statistics.json)

## v0.7.16 · Rigid translations under collision pressure

Moving both parts together after repeated collisions rescues all 19 MIDI starts
and loses 15 starts on the earlier boards. The total rises from 57 to 61 of 76.
All four boards are now development data.

[Experiment](docs/eco/translate/README.md) · [Paired replay](docs/eco/translate/report.png) · [Statistics](docs/eco/translate/statistics.json)

## v0.7.15 · A fourth board exposes a placement failure

On MIDI4MiSTer the frozen v0.7.14 policy and an earlier solver both scored
**0/19**. All 152 attempts failed placement. A separate calibration board passed
the same verifier. The paired ECO task now supports named plated header terminals.

[Experiment](docs/eco/holdout/README.md) · [Paired replay](docs/eco/holdout/report.png) · [Statistics](docs/eco/holdout/statistics.json)

## v0.7.14 · Account for the other channel's detour

The joint revision passed the last known FLIGHT condition on submission four.
Skew fell to **1.597 mm** against a 1.65 mm cap. This moved the offline solver
from 56/57 to 57/57 on the same three development boards. The 56 other paths
did not change.

[Experiment](docs/eco/coupling/README.md) · [Paired replay](docs/eco/coupling/report.png) · [Statistics](docs/eco/coupling/statistics.json)

## v0.7.13 · Remember routing priority and escape repeated length results

The solver improved from **52/57 to 56/57** on known starts. All 19 RP2040
starts passed under the original four-submission budget. FLIGHT P13 remains
above the skew limit. These are offline results on three boards.

[Experiment](docs/eco/recall/README.md) · [Paired replay](docs/eco/recall/report.png) · [Statistics](docs/eco/recall/statistics.json)

## v0.7.12 · Does a checked placement justify changing course?

The checked-site preference fixed one RP2040 regression and lost a FLIGHT
case. Both policies passed **52/57** starts, including 21/24 new axial probes.
The report separates those probes from the 33 development conditions.

[Experiment](docs/eco/safeguard/README.md) · [Paired replay](docs/eco/safeguard/report.png) · [Statistics](docs/eco/safeguard/statistics.json)

## v0.7.11 · Recover a routable incumbent after a near miss

After a skew-only failure, hold the longer channel's placement and adjust
the shorter one. This improved **24/33 to 31/33** with 106 submissions per
arm. Eight conditions improved and one previously passing E10 start regressed.

[Experiment](docs/eco/refine/README.md) · [Paired replay](docs/eco/refine/report.png) · [Statistics](docs/eco/refine/statistics.json)

## v0.7.10 · When should a local solver switch sites?

After a collision or routing dead end, the solver can switch to a new pair
from the full geometric search. Passes increased from **17/33 to 24/33**.
All seven gains converged to the same FLIGHT solution. The four-submission
limit, six probe pairs and first actions stayed fixed.

[Experiment](docs/eco/restart/README.md) · [Paired replay](docs/eco/restart/report.png) · [Statistics](docs/eco/restart/statistics.json)

## v0.7.9 · Can the solver predict the next collision?

A one-grid penalty saved two attempts on the known ORBIT cases. It changed
**none of the 24 new local trajectories**. Both solvers passed 17/33 matched
conditions, with all 16 failures on RP2040 and FLIGHT.

[Probe stress test](docs/eco/margin/README.md) · [Paired replay preview](docs/eco/margin/report.png) · [Statistics](docs/eco/margin/statistics.json)

## v0.7.8 · What if all six placements conflict?

On three boards and three search preferences per board, the standalone solver
went from **7/9 to 9/9** by trying an unprobed pair within the original four
submissions. The seven clear starts replayed unchanged. Both recovered starts
shared one path on ORBIT. Excluding additional component offsets reduced the
search space but saved no submissions.

```sh
uv run copperloop eco report docs/eco/recovery/summary.json
```

[Offline comparison](docs/eco/recovery/README.md) · [Board views](docs/eco/recovery/report.png) · [Statistics](docs/eco/recovery/statistics.json)

## v0.7.7 · Does the E10 handoff transfer?

The frozen E10 policy passed **8/8** new DeepSeek Flash sessions on FLIGHT and
ORBIT. Replaying those starts with the solver taking over after the first proposal
also passed 8/8. The agent followed all 11 updates, so the two paths were identical.
The standalone solver passed **4/6** controls. Two ORBIT searches exhausted their
one placement probe without finding a clear pair and submitted nothing.

```sh
uv run copperloop eco report docs/eco/transfer/summary.json
```

[Cross-board experiment](docs/eco/transfer/README.md) · [Board comparison](docs/eco/transfer/report.png) · [Statistics](docs/eco/transfer/statistics.json)

## v0.7.6 · Who should pick the next E10 move?

DeepSeek Flash solved the [same E10 brief](docs/eco/paired/E10.md) in **three submissions**.
The winning run brought the channel length difference from 1.997 to 1.731 to **0.911 mm**
against a 1 mm limit. The independent grader accepted the saved PCB at 87.228 points.

In 12 new sessions the agent passed **0/4** on its own, **2/4** with an initial
geometric shortlist and **1/4** with updated suggestions after failures. All arms
kept the four-submission cap and one placement probe of at most six pairs. After
the experiment we replayed the four adaptive starts with a deterministic solver
taking over after submission one. All four passed on submission three. Those
replays shared just two distinct first proposals and converged to one solution.

```sh
# Offline interactive comparison with both paths for each shared first proposal
uv run copperloop eco report docs/eco/search/summary.json
```

[Experiment and limits](docs/eco/search/README.md) · [Dashboard](docs/eco/search/report.png) ·
[Geometric search](src/copperloop/eco/paired/search.py) · [Results](docs/eco/search/statistics.json)

## v0.7.5 · Can an agent move two components and reroute four competing nets?

[Try E10 without seeing the solution](docs/eco/paired/E10.md). Clear two fixture slots on a
routed RP2040 board. Pick both resistor offsets and a routing order in four attempts.
The independent verifier checks the saved PCB, including locked copper, channel lengths
and refill changes outside the work window.

![E10 starting geometry with the two new fixture slots](docs/eco/paired/E10.svg)

DeepSeek Flash passed **0/4** E10 sessions. At one known feasible placement, **all 24**
routing orders passed KiCad DRC and connectivity, yet only **12** met the complete brief.
On two other boards, independent planning and planning with one successful E10 example
each passed **2/8** sessions. The effect went in opposite directions on the two targets.

```sh
# Practice without a model. Requires KiCad CLI 10.
uv run copperloop bench fetch
uv run copperloop eco practice --case E10

# Explore the archived sessions and controls without KiCad or a model.
uv run copperloop eco report docs/eco/paired/summary.json
```

[Study and limitations](docs/eco/paired/README.md) · [Dashboard](docs/eco/paired/report.png) · [Statistics](docs/eco/paired/statistics.json)

## v0.7.4 · Can an ECO agent correct a rejected plan?

In [108 DeepSeek Flash sessions](docs/eco/guard/README.md), a host-side geometry check
blocked **three conflicting proposals** before any board edits. Each time the agent
submitted a passing correction on its next try. Showing geometry facts alone yielded
35/36 passes. Both enforcement policies reached 36/36.

In a [separate recovery experiment](docs/eco/guard/README.md#matched-recovery),
each policy inherited the same five historical mistakes twice. The first correction
passed 8/10 times with facts alone, 10/10 with structured rejections and 9/10 with
a narrower MCP schema plus the same checks.

```sh
uv run copperloop eco report docs/eco/guard/summary.json
uv run copperloop eco report docs/eco/guard/repair/summary.json
```

[Main dashboard](docs/eco/guard/report.png) · [Recovery dashboard](docs/eco/guard/repair/report.png)

## v0.7.3 · Should an ECO agent have to check geometry?

DeepSeek Flash used the optional MCP check before its first submission in **36/36**
sessions. First submissions passed in **13/36** sessions without the tool,
**30/36** with optional checks and **32/36** with mandatory checks. Both groups
with the tool finished **34/36** sessions with a passing grade and no agent error.

[See all 108 sessions](docs/eco/preflight/README.md) · [Dashboard preview](docs/eco/preflight/report.png)

```sh
uv run copperloop eco report docs/eco/preflight/summary.json
```

## v0.7.2 · ECO skill and feedback ablation

In [144 live DeepSeek Flash sessions](docs/eco/study/README.md), the model passed
**32/36 with detailed feedback**, 31/36 with feedback and a checklist, 26/36
with basic verdicts and 24/36 with the checklist alone. All conditions had
three submissions per order. The [interactive dashboard](docs/eco/study/report.png)
shows the independent grade alongside exactly what each agent saw.

```sh
uv run copperloop eco report docs/eco/study/summary.json
```

The report works offline. See the [experiment protocol](docs/eco/study/README.md#reproduce)
for physical replay and a new billable run. These four repetitions use nine
related orders on three boards. The numbers describe this sample.

## v0.7.1 · DeepSeek plans local PCB repairs

[DeepSeek Flash](docs/eco/agent/README.md) chose which nets to keep, extend or
reroute and when to request human review. In one run on the nine ECO orders it
passed **5/9 on the first submission and 8/9 within three submissions**.
Six were physical repairs and two were justified reviews. On E09 the model
reversed an incorrect review decision, preserved a frozen net and rerouted
the other one. E01 remained unsolved.

```sh
uv run copperloop eco report docs/eco/agent/summary.json
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/agent/summary.json
```

The [interactive report](docs/eco/agent/report.png) rebuilds offline. Physical
replay uses KiCad CLI 10. To start a new paid run, set `DEEPSEEK_API_KEY` and
use `uv run copperloop eco run --case E09`. Omit `--case` for all nine.

## v0.7.0 · Local engineering changes on routed boards

Move an LED 2 mm and reconnect its two nets. KiCad finds no errors or opens,
yet refilling the board changes **0.06251 mm² of copper outside the work area**.
That passes one work order and fails another. A third order locks a specific
segment, which rules out the same reroute even with a relaxed area limit.

The [ECO benchmark](docs/eco/README.md) includes [nine work orders](docs/eco/orders)
on three routed PCBs and a standalone grader for external submissions. In
[36 scripted trials](docs/eco/summary.json), rerouting both nets passed **4/9**.
Selective repair completed **7 board changes and 2 justified reviews**.
These are calibration results for the benchmark. No model was evaluated.

```sh
uv run copperloop eco report docs/eco/summary.json
uv run copperloop bench fetch
uv run copperloop eco export --case E01
uv run copperloop eco grade --case E01 --board my-change.kicad_pcb
```

The first command builds an offline dashboard without KiCad. Use KiCad CLI 10
for physical submissions and `uv run copperloop eco verify` for the full suite.

## v0.6.5 · Confidence checks before switching placement strategies

The [guarded selector](docs/confidence/README.md) switches away from full recovery
only when the expected gain covers one retry and at least two nearby training
boards support the change. The offline report shows the layouts, votes, expected
gain and actual KiCad score for each retry.

On 31 public starts it passed **29/31**, up from **26/31** with adaptive selection
and level with fixed full recovery. It accepted just **2 of 28** proposed changes.
Both single-check controls also passed 29. This retrospective comparison leaves
the default solver unchanged.

```sh
uv run copperloop place solve docs/calibration/tasks/RP2040-02C.json --guard
uv run python docs/confidence/guard_study.py --report docs/confidence/summary.json
```

## v0.6.4 · Adaptive solver selection and search budgets

[Leave one PCB out](docs/selection/README.md) and use the other three to select
a repair strategy after each failed attempt. The new `--select` mode allocates
48 search slots between guided repair and an independent restart. Each retry
still submits one layout to KiCad.

On 31 matched public starts the selector passed **26/31**, compared with
**29/31** for full recovery and **27/31** for the best fixed policy learned on
the other boards. A separate budget-only check passed 29/31. Selection remains
experimental and opt-in.

```sh
uv run python docs/selection/study.py --report docs/selection/summary.json
uv run copperloop bench fetch
uv run copperloop place solve docs/calibration/tasks/RP2040-02C.json --select
```

The single-task example reproduces a failure. Inspect its search decisions in
`result.json`. The report also shows a successful switch on FLIGHT-04C.

## v0.6.3 · Which placement repairs transfer to new boards?

[Matched ablations on four PCBs](docs/ablation/README.md) start five solver
policies from the same measured failure and give them identical retry requests.
The original solver and full recovery passed **16/19 and 18/19** public starts
on the development boards. On two new projects, both passed **11/12** and
failed different tasks. Each single-feature removal passed 12/12 on this
small sample. Recovery remains opt-in.

```sh
uv run python docs/ablation/ablate.py --report docs/ablation/summary.json
```

The standalone HTML report compares the layouts and scores for all 88 starting
states. It also shows the separate DeepSeek Flash trials and an exploratory
eight-configuration analysis of a thermostat placement failure.

## v0.6.2 · Recovering from failed placements

[Compare 28 paired DeepSeek Flash runs](docs/recovery/README.md). After a failed
submission, `--recover` diagnoses routing and geometry faults, returns to the
best measured layout when useful and splits the search budget between repair
and a fresh search. KiCad checks one selection per attempt.

On three development tasks repeated four times, passes rose from **8/12 to
12/12**. Both policies passed the full 14-task regression and the five added
ORBIT tasks. In the regression, recovery used 19 vs 15 submissions and scored
87.47 vs 91.07. First proposals varied independently. Recovery remains opt-in.

```sh
uv run python docs/recovery/experiment.py --report docs/recovery/summary.json
uv run copperloop bench fetch
uv run copperloop place solve docs/calibration/tasks/RP2040-02C.json --recover
```

## v0.6.1 · Automatic tasks and difficulty calibration

[Generate and verify local placement tasks](docs/calibration/README.md) from
the pinned netlists. Fourteen of sixteen new tasks had a legal failing
start and a reproducible passing witness. DeepSeek Flash passed 7/7 easy,
4/4 medium and 0/3 hard tasks in one run per task.

```sh
uv run copperloop bench fetch
uv run copperloop place calibrate
uv run copperloop place solve docs/calibration/tasks/ORBIT-04S.json
```

## v0.6.0 · Cross-board placement evaluation

[64 DeepSeek Flash trials on two held-out boards](docs/generalization/README.md)
tested search preferences from STM32F4. On ORBIT all four policies passed
8/8. On RP2040, adaptive retrieval and fixed screening passed 4/8 each,
empty history 3/8 and full history 1/8. The extra adaptive pass came from
a task with **no available prior**. The compact RP2040 task still lacks a
verified passing layout and remains in the denominator.

```sh
uv run copperloop place study --cross-board
uv run copperloop place analyze docs/generalization/summary.json
```

The first command previews the schedule. The second rebuilds the interactive
report offline. [Protocol](docs/generalization/PROTOCOL.md) · [Per-board results](docs/generalization/statistics.json) · [Retrieval trace](docs/generalization/X4-R03-adaptive.json)

## v0.5.9 · Adaptive retrieval and recovery

[When should a placement agent request a previous layout?](docs/adaptive/README.md)
The model sees a quality summary before requesting a candidate. The host
prevents below-target copies and requires a fresh global search after a
failed transfer.

In 64 new DeepSeek Flash trials on the same four briefs, adaptive retrieval
passed **14/16**, full history **6/16**, and both empty history and fixed
screening **13/16**. Fixed screening had the highest mean score. All six
measured transfers in the adaptive group passed. [Four separate continuations](docs/adaptive/README.md#recovery-exercise)
test recovery from one fixed miss.

```sh
uv run copperloop place analyze docs/adaptive/summary.json
```

[Study design](docs/adaptive/PROTOCOL.md) · [Results](docs/adaptive/statistics.json) · [Agent trace](docs/adaptive/P10-R02-adaptive.json)

## v0.5.8 · Does placement memory help across repeated trials?

[72 new DeepSeek trials](docs/study/README.md) tested the same four briefs in
all six execution orders. The agent passed **22/24** with empty history,
**13/24** with full history and **21/24** after screening. All 11 losses
against the empty baseline with full history occurred on the two briefs
where no historical placement scored 70 or more.

Screening saved 30.9% of the tokens used with full history. Against empty
history its pass rate changed by −4.17 percentage points with a paired
95% bootstrap interval of [−20.83, +12.50]. The study covers one PCB.

```sh
uv run copperloop place analyze docs/study/summary.json
```

The offline report needs no model or KiCad installation. [Physical replay
instructions](docs/study/README.md#reproduce) · [Frozen protocol](docs/study/PROTOCOL.md)
· [Measured statistics](docs/study/statistics.json)

## v0.5.7 · Reusing placement candidates across objectives

[Can a layout from a different brief save a retry?](docs/transfer/README.md)
On P13, a fresh DeepSeek run scored **65.863** after three proposals. With history,
it selected a previous compact layout, which scored **77.170** under the separation
rubric after a fresh routing trial. On P12, starting from a weak prior hurt the result.

Across four tasks the agent passed 3/4 from an empty pool and 2/4 with all feasible
history. An exploratory run filtering history at 70 points passed 4/4. The tasks share
one board and each combination ran once. Two filtered runs saw no prior candidates.

```sh
uv run copperloop bench fetch
uv run copperloop place transfer --history docs/tradeoffs/summary.json --case P13
uv run copperloop place replay docs/transfer/summary.json
```

[Paired results](docs/transfer/transfer.json) · [P13 tool trace](docs/transfer/P13-agent_memory.json)

## v0.5.6 · Multi-objective placement

[Four paired tasks](docs/tradeoffs/README.md) ask the same solver to prioritize
compactness or separation on identical hardware. In the ten-part experiment
the rule policy increased the minimum switch-to-feedback gap from **1.12 to
5.006 mm** at the cost of **39.28 mm²** more bounding area. Swapping the
rubric reversed the ranking in both the eight- and ten-part comparisons.

Rules passed 4/4, DeepSeek with the solver passed both compact tasks (2/4),
and fixed-order search passed 0/4. These are single trials on one board.
After `uv run copperloop bench fetch`, run
`uv run copperloop place replay docs/tradeoffs/summary.json`. In the local
report, move the preference slider to explore measured Pareto alternatives.

[Results and retries](docs/tradeoffs/README.md#results) · [Cross-scores](docs/tradeoffs/tradeoffs.json)

## v0.5.5 · Joint placement of up to ten components

[Four new tasks](docs/joint/README.md) place 3, 5, 8 and 10 parts around a fixed
buck converter. In P9, DeepSeek's first layout connected all seven nets. The
fuse connection still measured **13.094 mm** against a 3.8 mm limit. On retry,
the agent prioritized the ferrite bead and input capacitor and changed its search
objective. The same router measured **2.063 mm**.

Both the agent and an offline rule guided the solver to 4/4 passes. Fixed-order
search passed 3/4. Each combination ran once on the same board. After
`uv run copperloop bench fetch`, reproduce all five policies' measured results
with `uv run copperloop place replay docs/joint/summary.json` without model access.

[Tool trace](docs/joint/hybrid-tools.json) · [All measurements](docs/joint/summary.json)

## v0.5.4 · Agent-guided placement

[DeepSeek now configures the solver](docs/cooperation/README.md). When the first
USB routing probe missed its 0.05 mm limit, the agent requested local refinement.
The measured mismatch fell from 0.15 mm to zero. The agent and an offline rule
policy both passed 5/5 tasks. Fixed-grid search passed 4/5.

After fetching the boards, run
`uv run copperloop place replay docs/cooperation/summary.json`
to reconstruct all 20 results without model access.

## v0.5.3 · Component placement

Can a legal placement still make routing fail its length budget?
[Four local placement tasks](docs/placement/README.md) move capacitors, an LED and
its resistor, and a USB protection IC on an unrouted STM32 board. Each legal
placement gets a fresh A* routing trial and a KiCad check.

In [one comparison](docs/placement/summary.json), pin-distance search passed 4/4.
Center-first packing passed 0/4 despite four legal placements. DeepSeek Flash
directly proposed coordinates and passed 0/4. Inspect the P4 counterexample to
see two short pad spans lead to a 0.65 mm mismatch against a 0.45 mm budget.

```sh
uv run copperloop bench fetch
uv run copperloop place replay docs/placement/summary.json
```

Open the local report to switch between pad spans and actual trial traces. Replay
uses KiCad 10 without model access. These tasks assess selected signals on one PCB.

![Two crystal load capacitors with three-terminal routing probes](docs/placement/review.png)

## v0.5.2 · Routing work orders

Two connected USB traces differ by **0.184314 mm**. With D+ locked, the agent tunes
D−. With both locked, a hard 0.05 mm limit requires review. A 0.25 mm acceptance
limit lets the agent keep the board and document the deviation.

[Eight work orders](docs/intent/README.md) test priority, protected copper, pair
geometry and conflicting requirements. In [one paired run](docs/intent/summary.json)
DeepSeek Flash and a policy given structured requirements each passed seven feasible
orders and escalated the conflict. A geometry-only baseline resolved two orders.

```sh
uv run copperloop bench fetch
uv run copperloop intent replay docs/intent/summary.json
```

The offline replay uses KiCad 10. Open the generated report and switch between I6,
I7 and I8 to compare the three decisions on identical input copper.

![I4 paired USB routing with measured parallel coverage](docs/intent/review.png)

## v0.5.1 · Competing nets

On a four-net task, routing USB_D+ first blocks USB_D−. Can the planner free the
channel while leaving the debug connections alone? [Five shared-channel tasks](docs/competition/README.md)
test ordering and selective rip-up on the same fixed-layout STM32 board. KiCad checks
the entire saved board after each round.

In [one paired experiment](docs/competition/summary.json), both DeepSeek and the
selective heuristic solved 5/5 tasks. The heuristic tore up four routes across the
suite and DeepSeek tore up seven. All 36 one-pass orderings were independently checked.

```sh
uv run copperloop bench fetch
uv run copperloop compete replay docs/competition/summary.json
```

Replay needs KiCad 10 and no model access. Click the M5 rounds in the local
viewer to compare retained copper, new paths and blocked signals.

![Two debug signals stay locked during a USB repair](docs/competition/review.png)

## v0.5.0 · Automatic routing

Can a model reconnect a signal without seeing the missing copper?
[Four real-board tasks](docs/routing/README.md) compare model-drawn paths with
model-configured A* under the same KiCad checks. In one DeepSeek Flash run the
two strategies passed **1/4** and **4/4** respectively. A fixed, offline A*
policy also passed 4/4. The sample is too small to attribute a gain to the model.

```sh
uv run copperloop bench fetch
uv run copperloop route replay docs/routing/deepseek.json
```

Replay requires KiCad 10 and no model credentials. Open the printed local report
to switch between attempts, reference tracks and front/back layers.

![Measured NRST layer transitions on the original STM32 board](docs/routing/review.png)

## Try it

Install Python 3.11+, [uv](https://docs.astral.sh/uv/) and [KiCad 10](https://www.kicad.org/download/).
Check that `kicad-cli version` prints 10.x. On macOS the executable is inside
`KiCad.app/Contents/MacOS`.

```sh
git clone https://github.com/Gainlos/copperloop.git
cd copperloop
uv sync --locked
uv run copperloop demo --layer auto --min-coverage 90
```

The **offline replay** uses a scripted Pydantic AI FunctionModel and pre-approves
the bundled board. The MCP worker, edits, KiCad, geometry checks and plots run locally.
Open the printed `report.html` link to compare every attempt and expand the tool trace.

### v0.4 · Let the planner choose the pour

Name a component and set physical goals. The planner queries the board over MCP,
finds the nearest ground via and decides **where to pour, on which side, and at
what clearance**. There is no list of candidate rectangles or parameter choices.
KiCad measures the result. The verifier counts only contiguous fill reaching the
target via and checks both its absolute area and its fraction of the rectangle.

```sh
uv run copperloop bench fetch
uv run copperloop plan --project stm32 --near C11 --min-area 48 --min-coverage 85 --max-area 90 --radius 7
uv run copperloop bench verify --suite open
```

After fetching the pinned inputs these commands run offline. Add
`--strategy feedback --dsh` to the `plan` command for a live, billable run with
your local dsh credentials. The open mode supports one outer-layer GND rectangle
on an isolated copy of the STM32F4 or Caldera fixture.

[DeepSeek's C11 trace](docs/planning/op-01-tools.json) shows how it chose a
7.50 × 7.35 mm back-side pour with 0.25 mm clearance and reached **95.46%**.
An initial Caldera run hit the token limit. A separate run with shorter tool
responses passed. Read the [results and offline replay instructions](docs/planning/README.md)
for both batches and the four-case heuristic baseline.

### v0.3.1 · Edit copper on real boards

The [real-board suite](docs/real/README.md) has **13 tasks on three pinned GitHub
projects**. Change an inner plane, cut a window on both layers or repair a ground
connection with a local pour. The verifier measures actual fill, via gaps, edits
outside the requested region and connectivity.

```sh
uv run copperloop bench fetch
uv run copperloop bench verify --suite real
uv run copperloop bench run --suite real --strategy smallest
```

Only the first command downloads project files. The other two run offline.
Open the report for **rz-10** and **rz-11** to see the repair and the cutout that
breaks connectivity. For a live run, use `--strategy feedback` with a configured
DeepSeek key. API charges may apply.

In one run per case, DeepSeek Flash solved **8/12** on its first attempt and
**12/12** with retries. The smallest-clearance rule solved **10/12** immediately,
then recovered on both via-gap tasks. The negative control is tracked separately.
[Inspect the measurements, upstream credits and limits](docs/real/README.md).

### v0.3 · Synthetic benchmark

The [ground-pour dataset](src/copperloop/benchmark/cases.json) has **18 tasks on
7 synthetic layouts**. It includes 15 feasible tasks and 3 negative controls.
In one pair the boards expose identical observations, yet the only valid choices
are on opposite sides. The independent verifier checks all 63 permitted task–plan
combinations against the labels.

```sh
uv run copperloop bench list
uv run copperloop bench verify
uv run copperloop bench run --strategy density
```

DeepSeek Flash solved 9 of 15 feasible tasks on the first try and all 15 within
budget. A simple track-density rule also solved all 15, with 13 first-try passes.
These are single runs on related synthetic layouts.

All three commands run without a model key. The batch report links each task to its
board plots, score breakdown and tool trace. Read the [scoring rules, measured baselines
and limitations](docs/benchmark/README.md) before comparing strategies. Use
`--strategy feedback --case cl-17 --case cl-18` with a configured provider to
try the ambiguous pair. Live API usage may incur charges.

### Live DeepSeek

With `DEEPSEEK_API_KEY` set in your environment, run the following command. If you
already use dsh, add `--dsh` to read its saved DeepSeek key instead. Live runs use
the provider's API and may incur charges.

```sh
uv run copperloop run --layer auto --min-coverage 90 \
  --prompt "Try the front first. Pour GND with a 1 mm inset and 0.3 mm clearance. Preserve the routing. If fill is below 90%, replan using the measured feedback."
```

- The default is `--model deepseek:deepseek-flash`. The opt-in `--dsh` reader uses
  `refs.DEEPSEEK_API_KEY` from `$DSH_HOME/.credentials.yaml` (default `~/.dsh`).
  It only works with the official DeepSeek provider and leaves dsh unchanged.
  Other Pydantic AI models such as `--model ollama:YOUR_MODEL` use their own credentials.
- Review each proposed edit in the terminal. For a hands-free run on the bundled
  fixture, pass `--approve-sample`. The CLI rejects combining it with `--board`.
- The provider receives the task, tool definitions and results including the board
  bounds, pad net names, estimated routing area, available plans and grades. Use only boards cleared for this
  purpose. The agent has no general file, shell or network tools.

### Three single-board checks from v0.2

Each row records one DeepSeek Flash run on the **same synthetic PCB** with KiCad
10.0.8. These examples show behavior under different constraints. They do not
estimate a model success rate. Click a case for its JSON evidence.

| Case | Target | Trial 1 | Trial 2 | Outcome |
| --- | ---: | --- | --- | --- |
| [Either side, prefer front](docs/example-result.json) | 90% | F.Cu 81.67% | B.Cu 96.48% | Pass |
| [Front only, two clearances](docs/clearance-result.json) | 80% | 0.65 mm 45.32% | 0.30 mm 81.67% | Pass |
| [Front only, fixed clearance](docs/locked-result.json) | 90% | F.Cu 81.67% | No legal alternative | Fail |

```sh
# Correct clearance while staying on the front
uv run copperloop run --layer F.Cu --clearance 0.65 --allow-clearance 0.3 --min-coverage 80

# Keep both the layer and the clearance fixed. Expect exit code 1
uv run copperloop run --layer F.Cu --min-coverage 90
```

## How the loop works

1. [The host](src/copperloop/cli.py) copies the source into a new workspace.
   `inspect_pcb` returns the outline, nets and the allowed parameter combinations.
   `--layer` defaults to F.Cu. Only `auto` allows both sides. The inset is fixed and
   each additional clearance must be explicitly permitted.
2. [The model](src/copperloop/agent.py) selects tools and arguments. `preview_zone`
   rejects proposals outside the allowed set and attempts to repeat a measured plan.
   Pydantic AI defers `apply_zone` for approval. The [MCP worker](src/copperloop/server.py)
   consumes that one approval and builds a fresh candidate from the normalized input.
3. [The verifier](src/copperloop/board.py) runs KiCad refill and DRC. It checks the
   zone count, net, layer, boundary, clearance and unchanged tracks, arcs and vias.
   Shapely unions the actual filled polygons and measures their intersection with
   the target rectangle. The threshold uses unrounded coverage. DRC errors or
   unconnected items fail the task. Warnings remain visible.
4. [The host](src/copperloop/experiment.py) returns the grade, failed checks, target
   and remaining attempts in the `apply_zone` tool result. The model chooses a new plan
   if needed. Passing or running out of alternatives or attempts disables the tools.
   The last measured board determines the verdict, even if the model claims success.

The default limit is three graded attempts (`--max-attempts` accepts 1–4). A run
also has limits of 14 model requests, 12 tool calls and 40,000 reported tokens
across approval pauses. Model requests use a 60-second timeout. KiCad commands
time out after 60 seconds each.

### Evidence and scope

Each completed run under `runs/` has `result.json`, `trace.json`, a self-contained
HTML report and the last candidate as `after.kicad_pcb`, **including failed trials**.
Each `attempts/NN/` directory holds the proposal, approval, board, DRC and grade.
Active time covers the agent loop and grading, excluding human approval time.
Traces keep tool arguments and results. Prompts, private reasoning and credentials
are omitted. Review board metadata before sharing reports.

Exit code **0** means pass, **1** means a measured failure and **2** means declined
approval, invalid input or execution error.

For `run --board path/to/file.kicad_pcb`, use a trusted, standalone two-layer PCB
with a single rectangular `gr_rect` outline on Edge.Cuts, a GND pad and no zones.
The only edit is one rectangular GND zone. Project settings, custom design rules
and schematics stay outside the workspace. Recheck the design in its original
project before fabrication.

### Develop

```sh
uv run ruff check
uv run ruff format --check
uv run pytest -q -rs
uv build --wheel
```

Tests use local chat protocol stubs and require no API key. The twelve
[KiCad integration cases](tests/test_end_to_end.py) run when KiCad 10 is on PATH.
The [repair integration test](tests/test_real.py) also requires `bench fetch`.

Source available under [MIT + NO CLAUDE (MITNC-1.0)](LICENSE).
See the [upstream license project](https://github.com/the-shop/mitnc) for the template.
