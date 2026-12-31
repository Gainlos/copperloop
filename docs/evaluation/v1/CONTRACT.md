# CopperLoop 1.x compatibility contract

The stable surface consists of the `copperloop eval` commands below and the [paired summary format](../../../src/copperloop/evaluation/paired.schema.json). The first protocol ID is `copperloop-eval-1.0.0`. Keep the archived plan, source digests and raw coverage with every result. An input, policy, scoring or budget change needs a distinct protocol before results are compared. Readers must retain access to existing v1 archives across compatible releases. A breaking change to these interfaces requires a new major version.

The experimental Python modules, HTML layout, internal working directories, legacy research tracks and provider availability are outside that compatibility promise. The repository includes development fixtures with known solutions. A passing run demonstrates a measured repair under the pinned checks on that task. It gives no assurance of manufacturability, signal integrity or generalization.

## Commands

| Command after `copperloop` | Output or effect | Access |
| --- | --- | --- |
| `--version` | Installed package version | Offline |
| `eval schema` | Draft 2020-12 summary schema on stdout | Offline |
| `eval plan --profile paired --out DIR` | Frozen `plan.json` | Offline, even with `--live` |
| `eval fetch` | Pinned, digest-checked public KiCad projects | Network on cache miss |
| `eval verify` | Rebuild failing starts and passing witnesses | Cached boards, KiCad |
| `eval audit --out FILE` | Independent grading regression results | Cached boards, KiCad |
| `eval run --profile paired --out DIR` | 36 local controls on three projects, summary and HTML | Cached boards, KiCad |
| `eval check FILE` | Validate a v1 summary and write its coverage as JSON to stdout | Offline |
| `eval report FILE --out PAGE` | Validate the archive, trust stored measurements and render HTML | Offline |
| `eval replay FILE --out PAGE` | Recreate both maps and regrade all distinct submitted paths | Cached boards, KiCad |

Use `--case H2` to restrict the plan or run. Repeat `--case` for several tasks. Use `--cache DIR` with commands that need boards to change the default `runs/upstream`. Keep plan and run arguments identical and start with an empty destination or its matching plan. A started paid session directory is never overwritten or resumed.

The unprofiled commands and the `20k` and `open` profiles retain historical behavior. Old reports and replays still work. For a v1 study always select `--profile paired`. The `paired-hybrid` variant explicitly adds a grid-assisted arm. The published v1 H2 study uses standalone agents only. The splits in `eval list` describe the original registry. The v1 manifest classifies all three inspected projects as development data.

### Exit codes

- **0** means the command succeeded. A completed study may include failed board repairs. A valid partial archive also passes `check`, `report` and `replay`. Check `overview.complete` for schedule completion.
- **1** means an incomplete live schedule, no eligible model, a grading mismatch or a failed submitted repair for the corresponding command. The run writes its measured evidence before returning incomplete status.
- **2** indicates invalid arguments, inconsistent evidence or a handled execution error. An interrupted process or an unhandled system failure may have no complete summary. Inspect the working directory before starting anything that incurs costs.

## Record semantics

Use the full `plan` and the tuple (task, model configuration, arm, regime, repeat) to identify a row. A model configuration includes provider, model ID, API protocol and reasoning effort. Controls use one repeat and one submission. Independent agent sessions get four actions and up to two submissions. A passing grade ends the session immediately.

- `rows` contains observed sessions only, sorted in schedule order. `journal` records dispatch and completion as positive and negative one-based session indices. `stopped` and `global_reason` retain breaker causes.
- `events` records parsed actions and tool responses. `transport` contains whitelisted provider telemetry, including failures without actions. `input_tokens` and `output_tokens` sum the reported counts in that session. Missing usage is unknown even if the recorded sum is zero. Preflight usage stays in `admission` and is separate from study totals.
- `attempts` holds independent board verdicts. A request cap without text is a runtime error. An exhausted action, submission or session budget without a pass is a budget failure. Invalid inputs and unmeasurable topology remain separate from measured reference gaps.
- `coverage.overview` includes local controls. Filter `coverage.models` or `coverage.cells` for a model-only denominator. Missing runs are excluded from observed successes and failures. Within a completed cell, `pass_at_1` is the mean session success, `pass_at_k` is any success and `pass_all_k` is unanimous success. Incomplete cells carry null rates.
- `coverage.pairs` compares adjacent input modes at equal task, model, arm and repeat. A win means only the right side passed. A tie means the pass flags agree, including two failures. Partial pairs retain matched counts and descriptive deltas. Only fully paired groups have a non-null `pass_delta`. Input token deltas use provider-reported input and exclude output. Character deltas cover serialized geometry.
- A digest detects accidental drift. The offline checks do not authenticate the author, the model provider or the archived measurements. Use native replay to check the geometry and the KiCad verdict against the pinned source projects.

## Optional paid H2 replication

The two commands with `preflight` and `run` below contact the configured provider and can incur charges. The client reads an existing local provider configuration. Do not copy credentials into a plan or archive.

```sh
uv run copperloop eval plan --live --profile paired --case H2 --out runs/live-h2
uv run copperloop eval preflight --live --profile paired --out runs/probe-h2
uv run copperloop eval run --live --profile paired --case H2 --preflight runs/probe-h2 --out runs/live-h2 --jobs 4
```

The [frozen E14 access probe](../v092/PROTOCOL.md) exercises two tools per model. The receipt is valid for one hour and certifies transport only. Passing lanes run independently. HTTP 401, 403 or 429 blocks new dispatch globally. Model-specific HTTP errors and malformed envelopes trip a lane immediately. Two consecutive runtime errors or exhausted sessions without a submission stop a model, as do four qualifying failures in the last five sessions. A failed board with a valid submission does not by itself trigger the breaker.

The default v1 H2 live plan schedules 12 local controls plus 48 model sessions. Preflight can use eight requests. Formal sessions can issue up to 192 requests in total. Each request allows 20,000 output tokens with a 360-second timeout. The host checks a 24,000 reported input-plus-output threshold **before** each next action. The final response may carry the session over that threshold. There is no automatic paid retry.
