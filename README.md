# CopperLoop

**Can a PCB agent pass DRC without doing the work?** Yes. The example board already
passes KiCad's design rule check. Its requested ground zone is still missing.

CopperLoop gives a Pydantic AI agent a narrow editing task, pauses for approval, then
checks the saved board independently. Start with an offline replay, or bring a
tool-calling model. [中文说明](docs/zh.md) · [Example result](docs/example-result.json) · [License](LICENSE)

![KiCad before and after. Both boards pass DRC, but only the candidate has a filled ground zone.](docs/report.png)

## Run the experiment

Install Python 3.11+, [uv](https://docs.astral.sh/uv/) and [KiCad 10](https://www.kicad.org/download/).
Make sure `kicad-cli version` prints 10.x. On macOS the executable is inside
`KiCad.app/Contents/MacOS`.

```sh
git clone https://github.com/Gainlos/copperloop.git
cd copperloop
uv sync --locked
uv run copperloop demo
```

Open the printed `report.html` link. The report includes the two KiCad plots, a
check-by-check comparison, and the tool trace. It works offline.

**What is scripted?** The demo uses a Pydantic AI `FunctionModel` to replay three tool
calls and approves only the bundled fixture. No model key is needed. The MCP process,
approval boundary, board edit, refill, DRC, geometry calculations and plots all execute.
The demo measures the resulting board, not language-model quality.

### Try to make it fail

The task requires a GND zone on the requested side, a 1 mm edge inset, the requested
clearance and at least 80% filled area inside the rectangle. The 80% threshold is specific
to this exercise. The original 48 × 30 mm board has six routed nets and 12 through-hole pads.

| Experiment | Measured fill | DRC errors | Result |
| --- | ---: | ---: | --- |
| Unmodified input | 0.00% | 0 | Fail |
| `uv run copperloop demo` | 81.67% | 0 | Pass |
| `uv run copperloop demo --layer B.Cu` | 96.48% | 0 | Pass |
| `uv run copperloop demo --clearance 0.65` | 45.32% | 0 | Fail |

These are local measurements with KiCad 10.0.8. In the last case the wider clearance
leaves too little copper. The process deliberately returns exit code 1.

## Use a model

Start a tool-capable local model on an Ollama endpoint. Substitute its installed name for
`YOUR_MODEL`. The CLI flags define the acceptance criteria. An optional prompt lets you
test whether the model translates a request into the correct tool arguments.

```sh
export OLLAMA_BASE_URL=http://127.0.0.1:11434/v1
uv run copperloop run --model ollama:YOUR_MODEL \
  --layer B.Cu --inset 1 --clearance 0.3 \
  --prompt "On the back of this board pour ground, 1 mm from the edge, with 0.3 mm clearance."
```

The model gets the task and MCP tool results including net names and bounds. Choose an
endpoint appropriate for your data. The host checks the proposed parameters against your
flags **before** asking you to approve the edit. A conflicting proposal or a refusal stops
the run without creating the candidate. The smoke test uses a local mock chat endpoint;
model performance has not been benchmarked.

## How it works

1. **Inspect.** [The CLI](src/copperloop/cli.py) copies the board to a fresh directory.
   KiCad normalizes the copy and checks the baseline. A private [stdio MCP worker](src/copperloop/server.py)
   exposes `inspect_pcb`, `preview_zone` and `apply_zone`. The model cannot supply a file path.
2. **Review.** [The agent](src/copperloop/agent.py) uses Pydantic AI deferred tool calls
   to pause before writing. The worker checks the preview against the recorded approval.
   It creates a new file exclusively, leaving the source alone.
3. **Verify.** [The grader](src/copperloop/board.py) runs KiCad's zone refill and DRC.
   It checks the requested net, layer, boundary and clearance, unions the actual filled
   polygons with Shapely, then measures their intersection with the target. DRC errors or
   unconnected items fail the run. Warnings remain visible.
4. **Review the evidence.** Each directory under `runs/` contains the original working copy,
   proposal, approval, candidate, KiCad reports, tool trace and [HTML report](src/copperloop/report.py)
   for a completed trial. `result.json` is the machine-readable verdict.

Exit codes: `0` passed, `1` failed a check, `2` invalid input, execution error or declined edit.

### Scope

Use `run --board path/to/board.kicad_pcb` only with a trusted, standalone two-layer
board with a single `gr_rect` on `Edge.Cuts`, a GND pad and no zones. One rectangular
GND pour is supported. No project settings, custom DRC rules, schematic or external
files are copied. KiCad checks a standalone copy under its available defaults.
This experiment cannot sign off a board for fabrication.

### Develop

```sh
uv run ruff check
uv run ruff format --check
uv run pytest -q -rs
uv build --wheel
```

The tests cover incorrect layers and nets, partial coverage, repeated polygons,
mismatched proposals, declined approvals, timeouts, and tool calls via a local chat
protocol stub. The three [KiCad integration cases](tests/test_end_to_end.py) run when
KiCad 10 is on PATH. The hosted Python job skips these cases without KiCad.

### License

Source available under [MIT + NO CLAUDE (MITNC-1.0)](LICENSE).
See the [upstream license project](https://github.com/the-shop/mitnc) for the template.
