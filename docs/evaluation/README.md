# CopperLoop evaluation protocol 0.9.0

Can an agent repair a real front-layer signal when the original route already passes DRC? The gate measures the sum of unsupported centreline lengths outside its terminal pads, over one connected piece of back ground containing two fixed contacts. This is a 2D geometric support screen. Impedance, current distribution, EMI and signal integrity remain untested.

[Observed results](RESULTS.md) · [Task registry](../../src/copperloop/evaluation/tasks.json) · [Study plan](plan.json) · [JSON Schema](../../src/copperloop/evaluation/summary.schema.json) · [Archive](summary.json)

## Reproduce without model access

From a checkout with uv, Python 3.11+ and KiCad CLI 10.0.8, run the following commands. Only the fetch step downloads project files. The report step needs neither board downloads nor KiCad.

```sh
uv sync --locked
uv run copperloop eval list
uv run copperloop eval report docs/evaluation/summary.json --out runs/study.html
uv run copperloop eval fetch
uv run copperloop eval verify
uv run copperloop eval replay docs/evaluation/summary.json --out runs/replay.html
uv run copperloop eval run --out runs/controls --jobs 2
```

* **Report** validates the manifest, order, exact repeat sets, action history, MCP replies, solver decisions, recorded gates, token sums and statistics. It trusts stored measurements and cannot certify an API exchange or a DRC run. Source bytes of the four pinned modules and task records must match the plan. This is consistency checking, without an authenticity guarantee.
* **Replay** additionally checks the KiCad version, restores each input by digest and regenerates local geometry. It rebuilds each distinct task and waypoint list once, checks every occurrence against the result and rejects measurement drift. Invalid duplicate or out-of-window inputs stop before writing a board. Every admissible submission gets a fresh saved board, zone refill and DRC. No model is called.
* **Verify** checks both the failing start and passing witness for each task. The evidence lives in [E14](e14.json) and [holdout](holdout.json). Use `--evidence DIR` outside the checkout. The installable package contains the registry, instrument code, schema and HTML template. Historical studies stay outside the wheel.
* **Telemetry** is separate. Session duration includes tools and grading. Input/output counts in trajectories come from the provider for parseable responses only. See the [transport accounting](RESULTS.md) before estimating costs.

## Admission and leakage control

| Task | Split at freeze | Source, MIT | Signal | Starting gap → witness (mm) | Limit (mm) |
| --- | --- | --- | --- | --- | --- |
| E14 | Development | [Thermostat](https://github.com/The-BlackJack/vaillant-789-thermostat/tree/0a238078bbd2c32b7ad64ea541808fe56f7a8fc9) | /OPTO_A | 1.127748 → 0.900856 | 1.0 |
| H1 | Held out | [Nixie clock](https://github.com/navoff/nixie/tree/7160764c7d431814ee690964101013c6735b3e89) | Net-(R22-Pad2) | 0.878975 → 0 | 0.1 |
| H2 | Held out, engineered opening | [Vibration monitor](https://github.com/AnooshZ/VibrationMonitor-MPU6050/tree/0edf33bf9471e0d2fac4fc01c4155b11b4801392) | /BOOT0 | 0.48 → 0 | 0.1 |

All defects are constructed. E14 locks a passing paired ECO at one published placement and retains the ECO gates, including the second signal. H1 perturbs a trace over existing relief in the plane. H2 additionally inserts a 0.48 mm square opening in the real ground pour before freezing both the start and the witness. Neither the board outlines nor the openings are inferred from the final score.

Commit `0d3195b` froze the prompt, public geometry, MCP tools, solver and scoring code before screening. The [admission procedure](../../src/copperloop/evaluation/admission.py) examined candidates without consulting policies. Among 45 candidate projects, one met the natural-gap admission rule within the search cap. A separate controlled-opening pass supplied H2. These projects have distinct owners, purposes, board files and layouts. Their source paths, commits and SHA-256 digests are in the registry. Upstream hardware and licenses are downloaded together. The prepared starts must have zero DRC errors and opens and fail only the projection gate. Original routes serve as independent witnesses on H1 and H2. Only two unseen projects were admitted. Any future tuning on these public cases makes them development data.

## Inputs, attempts and scoring

`eval export H1 --out runs/window.json` writes the public order used for direct input. `eval grade H1 submission.json --out runs/grade` accepts a waypoint object such as `{"waypoints":[]}` or an actual `.kicad_pcb`. Use a fresh destination. Exit codes 0, 1 and 2 denote pass, scored failure and invalid invocation/rejected input respectively.

The host pins project rules and unrelated geometry. A legal solution changes only the named signal on F.Cu, retains width and terminals, stays in the specified window, uses a simple chain of horizontal, vertical or 45° segments and satisfies the route length, connectivity, preservation and reference gates. An invalid chain is unmeasurable. Only a measurable, otherwise clean trace can fail as `projection`. Coordinates are absolute millimetres. Simplified map polygons have 0.025 mm tolerance. The blocked map uses an approximate clearance, so native checks have priority.

The naive control uses one corner when needed. The solver enumerates axis-aligned doglegs on a 0.125 mm grid, ranking collisions, reference gaps, length and bends. The two controls each execute once per input mode, including an actual MCP inspection for the tool mode. They use one fixed proposal within the same maximum submission budget. They receive no stochastic repeats.

The standalone agent chooses queries and submissions. The hybrid can also request an ungraded solver proposal after acquiring both maps. Direct input includes both maps from the start. MCP starts with the brief, terminal masks and initial route. Both conditions can request more maps through an in-process MCP server. The agent emits normalized JSON actions and the host dispatches calls. This compares map availability **and** the action cost of acquiring them. It does not isolate visual perception. Models have no filesystem access or upstream project identifiers in the order.

Each independent session has four actions, two submissions, a 100-second request timeout and a 1,900-token output cap per request. Requests stop once already recorded usage reaches 24,000 tokens. The last response can take the sum over this threshold. A successful submission ends the session. An interface exception stops it immediately. Invalid actions spend one turn. The schedule alternates input order across models, arms and repeats.

## Run management

**v0.9.1 requires a fresh [five-model preflight](PREFLIGHT.md) for all paid execution.** The commands below preserve the historical v0.9.0 plan and run local controls. Add `--calibrated` to plan a v0.9.1 study.

```sh
uv run copperloop eval plan --live --out runs/planned
uv run copperloop eval run --case H2 --out runs/h2
```

Planning never calls a provider. The default run executes only local controls. For an explicitly funded study, `eval run --live --preflight DIR` selects the calibrated five-model configuration, with `--limit N` stopping at an absolute session index including controls. Inspect the [known transport failures](RESULTS.md) before authorizing any replication. For three tasks the first 12 indices are local controls. `--resume` reuses completed records, including failures, only for the same plan. An incomplete session directory blocks new calls. Preserve it and investigate the interruption before starting another run. No automatic paid retry is performed.

The adapter reads the web profile under `DSH_HOME` or `~/.dsh` and resolves the RedEDA credential at runtime. It sends Messages requests with a fixed endpoint, no redirects and no transport retries. No secrets, raw reasoning, free-form model replies or server error bodies belong in the archive. New runs also write sanitized per-session `transport.jsonl` files so a truncated response with usage can be counted even if no text block survived.

## Docker and Harbor

```sh
docker build --platform linux/amd64 -f Dockerfile.kicad -t copperloop-kicad-smoke:090 .
docker run --rm --platform linux/amd64 --network none --cap-drop ALL \
  -v "$PWD/runs/upstream:/cache:ro" --entrypoint /opt/venv/bin/copperloop \
  copperloop-kicad-smoke:090 eval replay docs/evaluation/summary.json \
  --cache /cache --out /tmp/report.html
uv run copperloop eval harbor E14 --out runs/harbor/e14
DOCKER_DEFAULT_PLATFORM=linux/amd64 uvx --from harbor==0.32.0 harbor run \
  -p runs/harbor/e14 -a nop -o runs/harbor-jobs
```

The exporter follows Harbor's [separate verifier contract](https://docs.harborframework.com/tasks/separate-verifier). Docker Compose disables networking for both runtime containers. The agent sees only the public window and an instruction. Harbor transfers `/app/submission.json` to the separate verifier, where the pinned KiCad image rebuilds the submitted board from trusted inputs. The test writes a binary reward to `/logs/verifier/reward.txt`. The generated bundle includes upstream license files in the verifier context. Keep the whole bundle private during evaluation. No solution ships in the agent environment.

This Harbor task is a **single-submission direct-map** interoperability check. Its score does not enter the multi-turn matrix. The local integration check used Harbor 0.32.0 on E14, a temporary oracle script containing the published witness (reward 1) and a no-op agent (reward 0). The export does not include that script.
