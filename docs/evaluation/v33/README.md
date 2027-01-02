# Three-port product design · v1.1.0

[Scope before qualification](PLAN.md) · [Public delivery](demo) · [Three development controls](demo-results.json) · [Holdout commitment](lock.json) · [Participant contract](../../../src/copperloop/blind/instruction.md)

Can an agent turn terminal behavior into a working circuit, choose parts and deliver the actual CAD files? The participant receives a requirement, a blank source, a stock list and a standalone Python CAD writer. It chooses the graph, values, placement and every trace. The writer draws linked symbols, applies fixed through-hole packages and emits KiCad syntax and a parts list. The submission consists of [schematic](demo/submission.kicad_sch), [PCB](demo/submission.kicad_pcb), [BOM](demo/bom.csv) and [design source](demo/design.json). Keep an untouched copy for verification.

## Public example T00

A differential vibration recorder rejects slow common motion while retaining fast signals. The reference channel must still operate under load. The engineering example uses two 1 kΩ resistors and one 100 nF capacitor. The reference and monitored outputs react differently at high frequency.

<img src="board.svg" alt="Top copper, designators and outline exported by KiCad for the T00 delivery" width="510">

| One public design per method | Physical checks | AC checks within limits | Trace length | Lowest normalized margin |
|---|---|---|---|---|
| Fixed network | pass | 9/63 | 135.89 mm | −4.6561 |
| Exhaustive values on a fixed graph | pass | 63/63 | 135.89 mm | 0.2776 |
| agy engineering sample | pass | 63/63 | 128.27 mm | 0.1922 |

Each row has the same synthetic unit price of seven cents for the three parts. The search evaluates 17 × 17 × 12 stock combinations and maximizes the worst signed distance to a limit divided by the interval width. The agent sample has shorter traces and the search has more electrical headroom. The 63 checks are seven scalar intervals over four cases at nine tolerance points on **one** product. The two numerical implementations agreed within 1.2 × 10⁻¹⁶ V on these submissions.

The example came from a separate agy coding session given the T00 instructions and requirements. An earlier file-edit invocation was blocked before delivery. A fresh text-only request returned the circuit, BOM, layout and routes. The caller formatted the JSON and invoked the CAD writer without design edits. No model ID, cost or repeated-session claim attaches to this example. It did not use the Pydantic AI preview loop, which was tested separately with scripted tool calls.

## Reproduce the public example

Run from the repository root. Use new output paths. Export, editing, the baselines and CAD generation require no model or native tools.

```sh
uv sync --locked
uv run --frozen copperloop blind dev --out runs/t00
uv run --frozen copperloop blind prompt runs/t00 > runs/prompt.txt
uv run --frozen copperloop blind baseline runs/t00 fixed --out runs/fixed
uv run --frozen copperloop blind baseline runs/t00 search --out runs/search
uv run --frozen copperloop blind answer runs/t00 --out runs/rebuilt < docs/evaluation/v33/demo/design.json
diff -r docs/evaluation/v33/demo runs/rebuilt
```

For an external agent, give it only the exported kit in an isolated workspace. It can edit design.json and run `python3 cad.py design.json delivery` with Python 3.11+ and the standard library. Alternatively, send the public prompt to an external process and pipe its JSON answer into `blind answer`. The agent controls the contents of all four files through a bounded format. Arbitrary hand-edited KiCad dialects, new footprint libraries and SPICE programs are outside this protocol.

Use the pinned native image for a clean verification. Its entrypoint normally runs smoke tests. This command selects the grader explicitly.

```sh
docker build --platform linux/amd64 -f Dockerfile.kicad -t copperloop:1.1.0 .
mkdir -p runs/native
docker run --rm --platform linux/amd64 --network none --cap-drop ALL \
  --user "$(id -u):$(id -g)" --entrypoint /opt/venv/bin/copperloop \
  -e XDG_CACHE_HOME=/tmp/cl-cache -e XDG_CONFIG_HOME=/tmp/cl-config \
  -v "$PWD/runs/rebuilt:/input:ro" -v "$PWD/runs/native:/results" \
  copperloop:1.1.0 blind grade T00 /input --out /results/t00
```

The verifier rejects missing files, links, extra files, invalid stock, or a disagreement with the deterministic writer before invoking KiCad. It works on the supplied file bytes in a new directory, regenerates local libraries and runs ERC, XML export, DRC, refill, save and parity. It reads back pin nets, packages, part values and copper. Geometry, topology and procurement are separate gates. It generates an AC deck from verified parts and probes every required magnitude at nominal plus all independent tolerance endpoints. A second solver computes the complex nodal equations. A solver disagreement is a runtime error. Unmeasurable physical designs have no electrical score. The exit codes are 0 for pass, 1 for a rejected submission and 2 for an operational error. The private grade directory includes the saved project, measurements and file hashes.

## Optional model loop

`blind agent KIT --live --model PROVIDER:MODEL --api-protocol PROTOCOL --out SESSION` explicitly opts into network calls and provider charges. Use the provider's actual protocol label. The command records that declaration with the kit fingerprint, provider, model, default reasoning setting and limits before execution. The provider must be supported by the installed Pydantic AI adapters. No provider is contacted by default.

The model may call `preview_design` for AC estimates, clearance between bodies and stock, then `submit_design` to emit one delivery. It gets no candidates or native grade. Limits are five requests, four previews, 240 seconds, 8,192 output tokens per request and an aggregate 40,000-token usage limit checked from model usage. Provider requests may overshoot before the usage check. See plan.json, trial.json and delivery/ in the session. Delivery status only records file generation. Grade delivery/ separately. Interrupted, invalid, over-budget and provider failures must stay in the denominator of a future trial. The public-input baselines do not need a provider.

## Transport regression

A disposable two-source example exposed a defect before release. The fixed and search baselines placed a plated signal pad at grid point (23, 14) and routed ground straight through it on the opposite layer. KiCad reported a short and a solder-mask bridge. The shared layout now brings the return below the pad. Four [native controls](../../../tests/test_blind_native.py) exercise both baselines under both terminal roles using public frequencies. They check physical connectivity under permissive electrical limits. No sealed product or hidden score informed the repair.

## Custody of H01 and H02

A separate authoring session created both synthetic products, their stimuli and two witness designs each. It worked from the interface contract in its own folder. A generator assertion was returned to the author for correction before qualification. It never received the participant implementation. The integration session used aggregate validation results only. No blind item has been issued to a participant. The author's familiarity disqualifies that session from participation.

Both products share the 55.88 × 33.02 mm three-connector carrier, passive inventory and ideal RC assumptions. Their briefs, source labels, terminal roles, sets of stimuli and witness placements differ. The code checks these differences mechanically. One product is counted per authored source. Two graphs may still have similar transfer functions. This does not establish independent real-world board origins, author independence across products, unseen PCB geometry or supply-chain feasibility.

The custodian keeps raw inputs and evidence off the repository. Only commitments are distributed. The author directory contains H01 and H02, each with public.json, first.json and second.json. Use the [work order schema](../../../src/copperloop/blind/workorder.py) and [CAD contract](../../../src/copperloop/blind/instruction.md). One product uses two independent inputs, the other two loaded outputs. Each must include four to seven cases, changing loads and at least a decade of frequencies. The public differential example uses a third measurement role. Submission source files contain all component and routing decisions.

1. `blind freeze AUTHOR --out VAULT` requires a failed physical start, two passing graph-distinct designs and an electrically failing one-part substitution with valid CAD and available stock. All eight controls must satisfy their expected outcomes before lock.json exists. Pin a copy outside the vault. The original release commitment is [here](lock.json).
2. `blind status --vault VAULT --lock LOCK` checks implementation, input and evidence fingerprints. `blind replay --vault VAULT --lock LOCK` uses the native tools again and compares control outcomes, all gates, saved PCB hashes and full electrical measurements. It does not issue a kit.
3. Register participants and budgets before `blind issue H01 --vault VAULT --lock LOCK --out KIT`. A one-time issue marks the product exposed before copying. Distribute identical copies of KIT to the registered cohort. Do not mount the repository, author files, vault or verifier in a participant environment. Grade with `blind grade H01 DELIVERY --vault VAULT --lock LOCK --out PRIVATE`. Keep results private until all submissions close.
4. Use `blind retire H01 --vault VAULT --lock LOCK` after inspection or tuning. Exposure markers are custodian-maintained local state. They cannot detect out-of-band reads or rollback by the custodian. Protect that directory and retain a separate access log. An inspected item belongs in development even if its marker is missing.

The private replay matched all eight controls. The public commitment enables a custodian to verify the same files. It cannot independently reproduce hidden tasks without the vault. There are zero blind model runs and no model ranking. A future comparison should retain at least three independent sessions per product and arm, provider errors, timeouts and non-submissions, and report the paired product results separately from these controls.
