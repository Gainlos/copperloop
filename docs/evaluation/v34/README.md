# H01 and H02 · First blind product study

[中文摘要](../../zh.md) · [Frozen plan](plan.json) · [Preflight](admission.json) · [Registration](registration.json) · [Results](summary.json) · [Private replay receipt](replay.json)

**8 of 24 model sessions passed.** Across the four models, 10 sessions delivered all four files. KiCad accepted all ten. The electrical verifier measured eight passes and encountered two simulator errors. Both scripted controls produced valid layouts but failed the electrical requirements on both products. The larger source of lost attempts was the execution budget. Thirteen sessions reached an output or time limit.

## Three independent starts per model and product

The three digits in each group show pass@1 as a count out of three, pass@3 and pass^3. The last two are binary. Every scheduled session ran. A repeated deterministic control is one design per product.

| Participant | H01 · single / any / all | H02 · single / any / all | Files delivered | Median seconds H01 / H02 | Other outcomes |
|---|---|---|---:|---|---|
| deepseek-flash | 2/3 · 1 · 0 | 2/3 · 1 · 0 | 4/6 | 59.6 / 83.4 | 2 output limits |
| qwen4-max | 3/3 · 1 · 1 | 0/3 · 0 · 0 | 5/6 | 96.8 / 129.8 | 2 simulator errors and 1 output limit |
| glm-5.4 | 0/3 · 0 · 0 | 1/3 · 1 · 0 | 1/6 | 240.0 / 216.0 | 4 timeouts and 1 invalid tool argument set |
| MiniMax/MiniMax-M4 | 0/3 · 0 · 0 | 0/3 · 0 · 0 | 0/6 | 161.4 / 156.1 | 6 output limits |
| fixed | 0/3 · 0 · 0 | 0/3 · 0 · 0 | 6/6 | 0.002 / 0.001 | Electrical limits missed on both products |
| search | 0/3 · 0 · 0 | 0/3 · 0 · 0 | 6/6 | 0.006 / 0.013 | Electrical limits missed on both products |

- **H01 passed in 5/12 model sessions and H02 in 3/12.** Only Qwen on H01 passed three consecutive starts. DeepSeek passed twice on each. The eight passes have eight distinct source hashes. They do not represent eight distinct tasks.
- **Two H02 results remain unresolved.** Qwen submissions s02 and s24 passed eight checks before simulation. In both grading passes ngspice emitted singular-matrix warnings. The frozen parser rejects any warning. They count as observed non-passes and as runtime errors. Neither is a measured electrical failure. The provider transport error count was zero. No retry, replacement or post hoc change to the parser.
- **Passing designs still differ.** On H01, s23 used 127.0 mm of copper and had a worst normalized electrical margin of 0.0024. In s27 the same model used 142.86 mm and reached 0.1049. Margin is distance to the nearest limit divided by the allowed interval width. A larger value leaves more headroom under the modeled conditions.
- **The search control is narrow.** It reduced H01 violations from 41/54 to 36/54 but increased H02 violations from 90/108 to 99/108. Its objective maximizes worst margin on one graph, independent of violation count. The study does not establish superiority over a topology-search solver.
- **Reproducibility.** Every session was closed before scoring. Two independent offline grading directories produced byte-identical [summaries](results.lock) for 22 deliveries and 14 non-deliveries. The replay covers grading only. Model inference was not repeated beyond the registered three starts.

## Usage accounting

| Model | Requests | With usage | Input | Output | Previews |
|---|---:|---:|---:|---:|---:|
| DeepSeek | 10 | 10 | 12,381 | 105,612 | 4 |
| Qwen | 14 | 14 | 80,662 | 75,942 | 8 |
| GLM | 11 | 7 | 29,233 | 57,121 | 5 |
| MiniMax | 7 | 7 | 7,774 | 120,000 | 1 |
| Total | 42 | 38 | 130,050 | 358,675 | 18 |

Reported usage totals **488,725 tokens**. Four timed-out requests have no usage. Group statistics include only the 20 complete session receipts (445,505 tokens). The remaining 43,220 reported tokens came from earlier calls in sessions that later timed out. These are provider fields, not invoices. Elapsed times include preview calls and attempted generation, excluding later native scoring.

## How to read the experiment

Two independently authored synthetic briefs use **the same three-terminal carrier** and passive inventory. Their stimuli, terminal roles and requirements differ. The custodian checked two passing witnesses, a blank and a failing substitution for each before the [v1.1.0 lock](../v33/lock.json). Neither a repeat nor a tolerance sample adds a product. Treat this as a small paired study. It cannot establish a model ranking, unseen-board generalization or manufacturing readiness.

Each cold start received just the issued instructions and requirements. Models selected parts, nets, footprint locations and tracks. The host serialized the submissions into a bounded KiCad dialect. The only tools were optional `preview_design` (AC estimates, stock and mechanical checks, no copper checks) and one final `submit_design` (schematic, PCB, BOM and JSON source). No grading feedback, retries, internet, code execution, solver access, file reads or shared conversation history. The fixed control assigns preset values. Search maximizes worst normalized margin over the two-resistor, one-capacitor catalog on a preset graph. Controls see the same brief and get one delivery, but use local computations without a model token budget. Their repeats check determinism.

The [frozen plan](plan.json) records the rotating slot order, native tool schemas, four RedEDA model IDs, protocol and limits. The [registration](registration.json) binds it to the accepted T00 receipt and runner sources. Both products stayed sealed during calibration. Two earlier public probes received HTTP 400s from GLM and MiniMax. All four then previewed and submitted the known T00 fixture with automatic native tool selection and no thinking override. See [amendment and negative probes](PLAN.md). Reasoning is provider-default. Upstream model snapshots, effective reasoning and server caching are unverified. T00 used 20 requests separately, 16 with 23,658 reported tokens and four without usage.

- Each formal session has 240 seconds, at most five requests, four previews and 20,000 cumulative output tokens. The 40,000 reported-token guard checks before dispatch. The last input may take it over the guard. A call must return exactly one authorized tool block.
- Two slots run together. HTTP 401, 403 or 429 stops future pairs globally. Two consecutive runtime errors stop that model. A reserved session is never sent again. Budget and transport outcomes stay in the observed denominator. A skipped slot has no score.
- All participants finish before scoring starts. Fresh KiCad 10.0.8 ERC, netlist export, DRC with refill, save and parity run on the four saved files. Physical failure leaves behavior **unmeasured**. The verifier checks sourcing and compares ngspice 44.2 AC results against independent nodal analysis at nominal and all tolerance corners. It measures behavior only for physically valid designs. See the [verifier](../../../src/copperloop/blind/grade.py).
- Within each complete group, pass@1 is successes divided by three, pass@3 indicates any success and pass^3 indicates all three succeeded. All three rates are null for incomplete groups. Matched comparisons use the same product and repeat index. A shared index does not imply a shared random seed.

## Audit without a provider

From the repository root, choose a new output filename. The HTML is self-contained and in Chinese.

```sh
uv sync --locked
uv run --frozen copperloop cohort check docs/evaluation/v34 --lock docs/evaluation/v33/lock.json
uv run --frozen copperloop cohort report docs/evaluation/v34 --lock docs/evaluation/v33/lock.json --out runs/products.html
```

These commands verify fingerprints, recorded telemetry, submission identities, native gate consistency, group totals and 30 paired comparisons. They trust recorded native evidence and do not call models, KiCad or ngspice. Hashes detect changes relative to pinned files. They are not an externally timestamped attestation. The [summary](summary.json) contains counts, outcomes, commitments and tool metadata. Briefs, tool arguments, answers, raw reports and keys are excluded. The provider received the model-facing briefs. Do not reuse either brief for tuning and then count it as fresh.

## Private native replay

Only the custodian with the original closed cohort can regrade submissions. The host verifies every saved preview and deterministic control by exact replay before native grading. Keep the original numerical environment. A public T00 cross-check between macOS and Linux differed by up to 1.11 × 10⁻¹⁶ in preview magnitudes. Public audit therefore checks the exact recorded [T00 preview](t00-preview.json) against all four commitments. Private verification retains exact equality.

```sh
docker build --platform linux/amd64 -f Dockerfile.kicad -t copperloop:1.1.1 .
uv run --frozen python ci/cohort_native.py --image copperloop:1.1.1 --out "$PRIVATE/new-grades" \
  cohort score "$PRIVATE/first" --lock docs/evaluation/v33/lock.json \
  --registration docs/evaluation/v34/registration.json
cmp "$PRIVATE/new-grades/summary.json" docs/evaluation/v34/summary.json
```

The helper mounts only a fresh grading directory in a network-disabled container. It runs the pinned KiCad and ngspice binaries there and leaves the frozen participant and scoring code unchanged. No provider request or second issuance occurs. With identical native tools and numerical environment, `copperloop cohort score` also works directly.
