# E10 · Joint placement and four-net ECO routing

[Try the problem first, in Chinese](E10.md) · [Statistics](statistics.json) · [Measurements and prompts](summary.json) · [Source projects](../README.md#pinned-projects)

**Can an agent make room for a new fixture and still match two channel lengths?**
The main task uses the fully routed RP2040 board from FakeKeyboardMouse. Two new
fixture slots interfere with the USB circuit. The agent must choose where to put both
resistors and which of four nets gets the first chance at contested routing space.
It has four submissions. Two other boards test how well that decision transfers.

![The E10 calibration layout, the order sweep and the cross-board results](report.png)

## What made the problem hard

The [work orders](../../../src/copperloop/eco/paired/orders.py) allow translations of
−8 to +8 steps per axis at 0.25 mm per step. Neither resistor can stay at the origin
of its displacement grid. That gives **288 × 288 × 24 = 1,990,656** nominal proposals
per board before obstacles. Many are illegal or produce equivalent routes. We did
not enumerate the feasible set.

The [router](../../../src/copperloop/eco/paired/engine.py) starts from the original
project for each proposal. It keeps fixed copper and runs A* at 0.2 mm pitch on the
front layer. Earlier traces block later nets. No rip-up or new vias are available.
Each channel spans the two nets on opposite sides of its resistor. On E10 the
negative channel already has 4.894113 mm of fixed connector routing and 3.462500 mm
of MCU escape. Both count toward the 14.5 mm budget.

A host-side calibration fixed the two placements on each board and varied **only**
the priority. For E10 every order produced a connected board with zero DRC errors.
The next two rows use exactly the same locations.

| E10 priority | A (mm) | B (mm) | Absolute difference (mm) | Grade |
|---|---:|---:|---:|---:|
| 1 → 2 → 3 → 4 | 13.522399 | 14.433669 | 0.911270 | 87.253 |
| 4 → 3 → 2 → 1 | 18.136613 | 14.785141 | 3.351472 | 0 |

At those sites E10 passed exactly when net 1 preceded net 3. On E11 net 2 had
to precede net 4, otherwise the router failed. On E12 all orders passed at the
chosen sites. These are conditional results at one manually selected feasible
placement per board. The sweep measures sensitivity to ordering at that placement.
It cannot estimate the probability of finding good sites.

## Transfer experiment

We reuse three existing [pinned projects](../../../src/copperloop/real/placement.json)
with new simulated fixture changes and geometric limits. Targets include one other
USB circuit and two LED branches. Board identities, pin locations, courtyard shapes,
windows and obstacles change together. The LED length condition is synthetic.
These projects have appeared in earlier benchmarks, so this is a small cross-board
transfer check with no claim of unseen hardware or electrical qualification.

| Case | Component pair | Width (mm) | Cap per channel / difference (mm) | Fixed-site orders passing | Independent first → final | With E10 example first → final |
|---|---|---:|---:|---:|---:|---:|
| E10 · RP2040 USB | R1, R2 | 0.20 | 14.5 / 1.00 | 12/24 | 0/4 → 0/4 | Withheld |
| E11 · FLIGHT USB | R12, R13 | 0.20 | 9.5 / 1.65 | 12/24 | 1/4 → 1/4 | 0/4 → 2/4 |
| E12 · ORBIT LEDs | R5, R4 | 0.25 | 19.0 / 4.00 | 24/24 | 0/4 → 1/4 | 0/4 → 0/4 |

The [runner](../../../src/copperloop/eco/paired/runner.py) records the prompts,
source example and public observations before launching separate sessions. The
scheduled order of the target conditions alternates across repeats. Parallel jobs
can finish in any order. All three cases have a cold arm. Only the two targets get
a second arm with the successful E10 calibration offsets and priority appended to
the prompt. This example came from the host. No live session on E10 saw it or found
a passing proposal. Applying the example unchanged to each target failed placement
on both boards. Those direct copies and the 72 sweep trials are separate controls.

**DeepSeek Flash passed 2/8 target sessions in each arm.** The example arm recovered
twice after initial failure on FLIGHT and lost the one pass on ORBIT. With four
repeats on each of just two targets, these opposite changes do not establish a
reliable gain or loss. Repeats are model draws on the same task.

On E10, four of 15 submissions failed placement, four failed routing, and all
seven generated boards missed both length gates. The smallest observed difference
was 1.179898 mm and both channels there exceeded 14.5 mm. In round one the agent
kept both sites and tried four priorities, even after net 2 failed when
routed first. That pattern suggests a useful next experiment on when to change
positions after a routing failure.

## What the agent sees

- The [MCP interface](../../../src/copperloop/eco/paired/server.py) exposes
  `inspect_pair` first. It returns the work order, original courtyards, endpoints,
  fixed lengths and fixture slots. The full obstacle map stays with the router.
- Once before submission, `probe_sites` checks up to six pairs picked by the
  agent for placement conflicts only. All 20 sessions used it.
- `submit_pair` takes two offsets and a permutation. A placement or routing failure
  uses a slot. Malformed or duplicate calls may use model requests without producing
  a proposal. A blocking index indicates overlap with one individually routed path.
  It does not prove that all routes are blocked.
- The [planner](../../../src/copperloop/eco/paired/planner.py) returns placement
  conflicts, routing diagnostics or the measured grade and remaining budget.
  Success closes submissions. Limits are four proposals, seven model requests,
  six successful tool calls, 32,000 total tokens and a 150-second session timeout.
  Flash thinking was disabled. The prompt and example are in the archive.

Seven sessions hit `UsageLimitExceeded` at seven requests. Six had submitted four
proposals and one E10 session had submitted three. None passed. All 20 sessions
remain in the denominator. The [tool event log](tool-events.json) shows 11 retries
in 10 sessions. All followed an already used placement probe and tried to call
that tool again. All seven capped sessions had such a retry. This makes adherence
to the tool budget relevant when interpreting the routing results.

A session counts as a pass if any measured proposal
passes. The first-pass column uses just the first submitted proposal. Exception
counts are reported independently. Failure gates can overlap within a proposal.

## Independent grading

The [grader](../../../src/copperloop/eco/paired/verifier.py) takes a saved PCB,
restores the original project rules, refills zones, runs KiCad DRC and reads back
the board. It checks protected objects before and after KiCad normalization.
Only the two translations and unlocked target segments may change. Each editable
route must be one simple chain from pad center to pad center or to the specified
launch point. Channel lengths sum per-net centerline unions on each layer, including
fixed segments and excluding vertical via distance. Outside-fill change sums the
symmetric difference per zone and layer outside the window, capped at 0.1 mm².
The two channels share a length cap. Their absolute difference has a separate cap.

Any failed gate scores zero. Passing boards earn 80 points plus up to 10 for the
fraction of original target centerlines retained on their original layers and
10 × (1 − measured difference / allowed difference). Length matching is a geometric
proxy. Coupling, impedance, delay, signal integrity and manufacturability require
separate review.

## Reproduce

Run from the repository root with Python 3.11+ and uv. The report checks internal
consistency and uses only the archived measurements. Physical replay additionally
recomputes inputs, all site probes and each distinct proposal with the pinned
projects. Use KiCad CLI 10.0.8 for the recorded geometry. The study contains 71
model proposals and 74 controls. Across these 145 records there were 144 distinct
board-specific proposals, 105 board grades and 40 failures before board generation.

```sh
uv sync --locked
uv run copperloop eco report docs/eco/paired/summary.json

# Requires KiCad CLI 10. Fetch sources once.
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/paired/summary.json
uv run copperloop eco challenge --case E10
uv run copperloop eco practice --case E10

# Export just the inputs or grade a trusted candidate from an external solver.
uv run copperloop eco export --case E10
uv run copperloop eco grade --case E10 --board submission.kicad_pcb
```

Practice accepts newline-delimited JSON as described in [the brief](E10.md).
It enforces the probe and proposal budget within one invocation. External grading
checks only the artifact. Use trusted files because KiCad runs locally.

The following command makes **billable** DeepSeek calls. Use `DEEPSEEK_API_KEY`
or append `--dsh` to read local dsh credentials. Add `--case E10` for just the four
independent source sessions. The default offline challenge runs calibration only.

```sh
uv run copperloop eco challenge --live --repeats 4 --jobs 3
```

The live command saves partial attempts and returns status 1 if any session reports
an execution error, including the request cap. Review `statistics.json` and the
individual rows even when this occurs. The public archive contains structured
measurements, proposals, replies, probes and usage. Running the experiment locally
also writes tool traces, board copies and DRC files. Replay reproduces physical
outcomes without making new model calls.
