# CopperLoop

[中文说明](docs/zh.md) · [Quickstart](#quickstart) · [Try your own agent](#try-your-own-agent) · [Reproduction guide](docs/reproduction.md) · [Changelog](CHANGELOG.md) · [License](LICENSE)

**CopperLoop is a Python benchmark for PCB design agents.** It records what the agent measured, which edits it made and whether the saved schematic, board and bill of materials (BOM) meet the engineering brief.

**Can an agent catch every fault and still pick the wrong circuit?** In [v1.18.8](docs/evaluation/v115/README.md), a fixed sampling policy detected every failing design on a lever interface. It still overestimated the voltage margin of its preferred design. An adaptive policy selected a better combination of three resistors on the same routed board.

| Design | R1 / R4 / R6 | Estimated minimum margin | Independently verified margin |
|---|---|---:|---:|
| L177 · fixed sampling | 4.93 / 51 / 10.7 kΩ | 326.440 mV | 292.873 mV |
| L250 · adaptive sampling | 6.04 / 82 / 11.5 kΩ | 294.237 mV | **294.237 mV** |

Both designs passed KiCad 9 and 10 electrical and design rule checks. KiCad 10 reported 13 footprint library warnings per design. The margins come from a [static circuit model](docs/evaluation/v114/README.md). These were scripted policies on a development circuit, with no hardware measurements or new model calls.

## Quickstart

Install [uv](https://docs.astral.sh/uv/) and use Python 3.11 or later. Setup may need network access. The examples below run offline after setup, without KiCad or API keys.

```sh
git clone https://github.com/Gainlos/copperloop.git
cd copperloop
uv sync --locked
uv run --frozen copperloop marginboard check docs/evaluation/v115
uv run --frozen copperloop reserveaudit report docs/evaluation/v113 preferences.html
```

The first check verifies archived evidence for L177 and L250. Look for `gain_mv` of `1.364262`. The second command builds a local HTML report. **Open `preferences.html` in a browser** and try stock order **629** in the Chinese-language viewer.

| Requested margin | Selected design | Trace added or removed | Via changes |
|---|---:|---:|---:|
| 50 mV | 51.883 mV | 131.750 mm | 13 |
| 75 mV | 35.688 mV | 37.524 mm | 2 |

Why does a higher target lead to a lower margin? This order tops out at 51.883 mV. The target is a soft preference. When it is unreachable, the planner falls back to the electrically valid option with the least routing change. [Inspect the measurements and decision rules](docs/evaluation/v112/README.md).

<details>
<summary>Preview the interactive stock explorer</summary>

[![Order 629 with two design choices, voltage margins, trace edits and via changes](docs/images/preferences.png)](docs/evaluation/v113/README.md)

</details>

## What CopperLoop measures

| Question | Finding | Scope |
|---|---|---|
| [Did the agent deliver consistently?](docs/evaluation/v59/README.md) | 96 historical model attempts produced 59 complete submissions and 49 original passes. At the 80k output cap, all eight model–task pairs passed at least once. Only three passed all three runs. | Four models, two briefs sharing one carrier. The initial and budget studies had different time limits. |
| [Did self-tests miss a fault?](docs/evaluation/v109/README.md) | Fixed probes wrongly accepted 29 orders. Choosing probes from circuit sensitivities reduced that count to zero and referred 3,149 infeasible orders for review. | 175,616 stock combinations on one fixture, with 28 measurements per order. The revised policy used known development failures. |
| [Can an electrical check change the verdict?](docs/evaluation/v36/README.md) | Seven submissions that triggered ngspice errors met the AC requirements on independent reanalysis. The original scores remain intact. | Two replays of 59 model deliveries and 12 deterministic controls. |

The [circuit search](docs/evaluation/v104/README.md) covers 12 wiring choices and 512 resistor combinations per choice. Of those 6,144 candidate circuits, 268 met all static requirements.

The [public PCBA-Bench comparisons](docs/evaluation/v63/README.md) use separate development submissions. The [pen dock](docs/evaluation/v75/README.md) scored 0.29 and the [eight-layer hub](docs/evaluation/v82/README.md) scored 0.26. Both [VP-AUX attempts](docs/evaluation/v98/README.md) exited verification without a score. These results concern specific engineering programs and do not support a model ranking.

## Architecture

1. **Agent App** · The [host](src/copperloop/cli.py) gives a participant a brief, tools and a budget. The [Pydantic AI agent](src/copperloop/agent.py) can revise a copper pour using feedback from KiCad. The [MCP repair study](docs/evaluation/v102/README.md) records each observation and revision. The [engineering review workflow](docs/evaluation/v37/README.md) supports approval, rejection and rollback.
2. **Agent Eval** · The verifier [reads the saved artifacts](src/copperloop/netboard/recover.py), checks required connections and re-evaluates electrical limits. The [native workflow](ci/marginaudit.py) also runs KiCad. The available checks depend on the task.
3. **Review** · Compare the tool trace, failed requirements and final files. [Historical evidence](docs/evaluation/v59/README.md) separates missing submissions, budget exhaustion, execution errors and engineering failures.

```sh
uv run --frozen copperloop fieldrepair report docs/evaluation/v102 --out repair.html
uv run --frozen copperloop evidence report docs/evaluation --out evidence.html
```

Use fresh output filenames on repeat runs. These reports read archived observations. To rerun physical checks, follow the [native project instructions](docs/evaluation/v115/README.md) or the [stable paired benchmark](docs/evaluation/v1/CONTRACT.md). A valid archive can include failed or unfinished work.

## Try your own agent

Export a [public circuit design exercise](docs/evaluation/v33/README.md) and a prompt for a participant. Give the participant only its exported kit and instructions. Keep the grader and known solutions outside its workspace.

```sh
uv run --frozen copperloop blind dev --out runs/t00
uv run --frozen copperloop blind prompt runs/t00 > runs/prompt.txt
```

For a local MCP demo, install [KiCad 10](https://www.kicad.org/download/) and make `kicad-cli` available. A scripted agent pours copper, reads verification feedback and can revise its work on the bundled board.

```sh
uv run --frozen copperloop demo --layer auto --min-coverage 90
```

### Live DeepSeek

[Live examples](docs/reproduction.md#live-deepseek) are optional and may incur charges. Use only boards cleared for provider access. Keep credentials outside the repository.

## Development

```sh
uv run --frozen ruff check
uv run --frozen ruff format --check
uv run --frozen pytest -q -rs
uv build --wheel
```

[CI](.github/workflows/test.yml) checks the installed wheel and runs a separate native KiCad job. The [1.x contract](docs/evaluation/v1/CONTRACT.md) covers the documented `eval` commands and paired summary format. See the [study index](docs/evaluation/DEVELOPMENT.md) for experimental workflows.

Source available under [MIT + NO CLAUDE (MITNC-1.0)](LICENSE). Third-party materials retain their respective terms.
