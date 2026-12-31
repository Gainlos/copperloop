# CopperLoop

**A PCB agent benchmark with independent KiCad verification.** CopperLoop gives agents a board-editing task, grades the saved board against design rules and geometric targets, and records how each agent uses feedback. [中文说明](docs/zh.md) · [Quickstart](#quickstart) · [v0.9 protocol](docs/evaluation/README.md) · [Five-model results](docs/evaluation/RESULTS.md) · [Version history](CHANGELOG.md) · [License](LICENSE)

## v0.9.3 · Geometry and grader audit

The merged H2 obstacle map covered a legal 0.7375 mm pad exit. The new map preserves boundary contact and still catches a 0.10 mm clearance violation inside that same pad. Five false warnings were removed across 17 labeled paths. All 19 verifier fixtures matched their expected outcomes. [Evidence, limitations and commands](docs/evaluation/v093/README.md)

```sh
uv run copperloop eval report docs/evaluation/v093/controls.json --out runs/open-report.html
```

## v0.9.2 · Four models at 20,000 output tokens

**26 of 36 observed model sessions passed.** All four models reached the difficult H2 board. Ten requests exhausted the new output limit without a text action. Per-model breakers left 108 sessions unrun, so this study cannot rank models. MiniMax solved H2 twice with the same four-bend route where the solver left a 0.48 mm gap. [Results, token use and replay](docs/evaluation/v092/README.md)

```sh
uv run copperloop eval report docs/evaluation/v092/summary.json --out runs/20k-report.html
```

## v0.9.1 · Check model access before starting a study

**Four-model follow-up.** All four models passed the revised MCP check. The live study then stopped when DeepSeek hit the 6,000-token output cap twice. No model submitted a trace. [See the interrupted study and accounting](docs/evaluation/core4/README.md).

**Four of five models completed the E14 MCP preflight.** RedAtlas returned HTTP 502, so the host blocked the formal study after nine preflight requests. Each model must inspect the board window and request a solver proposal. A circuit breaker stops admitted runs on provider failures or repeated empty sessions. [Preflight evidence and operating limits](docs/evaluation/PREFLIGHT.md)

## v0.9.0 · Real-board reference-plane repair

A route on a thermostat, a clock and a vibration monitor passes DRC on each project while failing a geometric ground-support limit. Each task includes a verified repair. A solver handles two projects. It misses the third even with direct access to both local maps.

**The five-model run exposed a transport problem.** Of 180 scheduled sessions, 178 ended in runtime errors, one exhausted its action budget and one accepted the solver's suggestion. Both deterministic controls already found that same route. The evidence is insufficient to rank the models. [Read the failure breakdown](docs/evaluation/RESULTS.md).

[![H1 route, initial path, verification result and tool timeline](docs/evaluation/dashboard.png)](docs/evaluation/README.md)

Explore all 192 archived sessions without KiCad or provider access after installing dependencies.

```sh
uv run copperloop eval report docs/evaluation/summary.json --out runs/study.html
```

## Problem

A PCB edit can pass design rule checks and still miss a physical target such as 90% ground fill or a continuous reference plane. CopperLoop closes that gap by returning measured failures and remaining attempts to the agent, which can revise its plan on a new board copy.

On the example board both sides passed DRC. The front reached **81.67%** and failed the 90% target. The agent then selected the back and reached **96.48%** with the original routing intact.

![Original PCB, first attempt below the 90% target, and second attempt passing all five checks](docs/report.png)

## Architecture

The [evaluation package](src/copperloop/evaluation) owns the v0.9 task registry, controlled direct versus MCP inputs, execution schedule and artifact replay. The original copper-pour demo below illustrates the edit and verification loop.

1. The host copies the source board into a fresh workspace. `inspect_pcb` returns the outline, nets and allowed parameter combinations. Only `--layer auto` permits both sides, and each extra clearance needs explicit permission.
2. The agent chooses MCP tools and arguments. `preview_zone` rejects proposals outside the allowed set and repeats of measured plans. Pydantic AI pauses for approval before `apply_zone`. The MCP worker consumes one approval and builds a fresh candidate from the normalized input.
3. KiCad refills the candidate and runs DRC. A Python verifier compares protected tracks, arcs and vias, checks connectivity and measures actual filled copper with Shapely.
4. The host returns the grade, failed checks, target and remaining attempts in the `apply_zone` tool result. Passing or exhausting attempts disables the tools, and the last measured board sets the verdict.

Key files include [the host](src/copperloop/cli.py), [the agent](src/copperloop/agent.py), [the MCP worker](src/copperloop/server.py) and [the verifier](src/copperloop/board.py).

## Signature findings

These results include negative outcomes and define the current evidence limits.

### v0.8.1 · Grid parity with DeepSeek

On eight known layouts, a 1 mm grid planner and the recorded DeepSeek first answers both passed 8/8. Straight traces passed 1/8 despite zero DRC errors and opens. The passing routes differ in length, bends and edge clearance. On R08 the archived model route used 0.828 mm more length and two more bends for 0.207 mm more edge clearance. This is a post-hoc replay of one small synthetic panel, with no new model calls.

[Calibration and results](docs/return-path/calibration/README.md) · [Compare routes](docs/return-path/calibration/panel.png) · [KiCad CI](docs/return-path/ci.md)

### E14 · A transfer failure on a fifth board

The collision guard that recovered 15 starts on four development boards declined a useful joint move on the thermostat PCB. The guarded policy passed 1/19 starts. Its predecessor passed 19/19. Both policies made the same first submission, and the 18 losses diverged inside the four-attempt budget.

A later return-path audit of archived E14 passing routes found the unsupported length under /OPTO_A grew from 0.0005 mm to 0.9009–1.1277 mm after the ECO, while /K7R stayed at 0. The screen covers geometric pour support only.

[Thermostat experiment](docs/eco/thermo/README.md) · [Return-path transfer](docs/return-path/README.md#transfer-to-an-archived-pcb) · [Paired replay](docs/eco/thermo/report.png)

### E13 · Zero transfer on a fourth board

Neither frozen solver passed any of 19 starts on MIDI4MiSTer. All 152 submissions failed placement. An independently built legal board passed the same grader at 87.659. The result covers one held-out board with 19 starting probes, and follow-up work on E13 treats it as development data.

[Holdout study](docs/eco/holdout/README.md) · [Failure matrix](docs/eco/holdout/report.png) · [Measurements](docs/eco/holdout/summary.json)

## Quickstart

Requires Python 3.11+, [uv](https://docs.astral.sh/uv/) and [KiCad 10](https://www.kicad.org/download/). Check that `kicad-cli version` prints 10.x. On macOS the executable is under `KiCad.app/Contents/MacOS`.

```sh
git clone https://github.com/Gainlos/copperloop.git
cd copperloop
uv sync --locked
uv run copperloop demo --layer auto --min-coverage 90
```

The demo is an offline replay with a scripted Pydantic AI FunctionModel and a pre-approved bundled board. The MCP worker, edits, KiCad, geometry checks and plots run locally. Open the printed `report.html` to compare every attempt and expand the tool trace. Live runs need credentials and may incur API charges. See [Live DeepSeek](#live-deepseek) and [Version history](CHANGELOG.md).

## Usage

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
