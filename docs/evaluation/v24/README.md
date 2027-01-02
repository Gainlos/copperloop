# Repeated, matched public trials

[Prospective protocol](PLAN.md) · [Frozen schedule](paired/plan.json) · [Paired results](paired/summary.json) · [Measurements](paired/records.json) · [Actor declarations](actors.json)

Across six fresh, serial Harbor jobs, the first nominal fit passed 9 of 12 attempts. The worst-corner fit passed 12 of 12. **One board accounts for the entire difference.** Each policy produced the same submission on each board in all three runs. All 6,888 recorded observations agreed with the independent circuit calculation.

| Project | Nominal fit | Corner margin | Change in pass@1 |
|---|---|---|---|
| StickHub | 3/3 | 3/3 | 0 |
| ColdFire | 0/3 | 3/3 | +1 |
| PIC programmer | 3/3 | 3/3 | 0 |
| Video | 3/3 | 3/3 | 0 |
| Mean over projects | 75% | 100% | +0.25 |

With identical repeats the fractions of boards passing at least once (pass@3) and every time (pass^3) equal the mean per-trial success rate (pass@1). The three nominal failures were electrical. No trial was missing, interrupted or over budget. Median times in the participant step were 648.5 and 696.5 ms respectively. Median full trial times were 25.212 and 26.231 seconds on a shared development machine. These include orchestration, setup and verification. All cost and token fields were absent.

The participants are deterministic family-specific scripts on four known boards. Only the scripts were rerun. The outcomes were anticipated from [earlier exploration](../v21/README.md). This supports a reproducibility check, with no claim of statistical superiority or model performance.

## Reproduce this experiment

Create a new public receivers package with the [suite command](../v20/README.md). Keep private positive controls out of the input. Run the following from the source checkout. Both base images and Harbor 0.32.0 must be locally available. The controls runner launches only the two named scripts. Use a new destination.

```sh
root=$(mktemp -d)
uv run --frozen copperloop experiment plan /reports/receivers \
  --actors docs/evaluation/v24/actors.json --verifier-image copperloop:dev \
  --repeats 3 --out "$root/plan.json"
sh ci/run_receiver_controls.sh /reports/receivers "$root/jobs"
uv run --frozen copperloop experiment audit "$root/plan.json" /reports/receivers \
  "$root/jobs" --out "$root/audit"
uv run --frozen copperloop experiment check docs/evaluation/v24/paired
```

The raw import checks the exact bundle, agent and model identities, limits, order, unassisted isolated verifier, stored artifacts, component bindings, native result and reward. An archive check recomputes the measurements and aggregation using the compact evidence. Neither launches KiCad or authenticates the Harbor host. Bind the verifier image by digest when sharing results across machines. The recorded experiment used a local image tag.

## Bringing a different participant

The first key in the actors file defines the baseline. Each actor needs its Harbor selector, reported name and version. A model actor declares kind `model`, provider, model, api_protocol and reasoning_effort before execution. The adapter must report the provider and model separately, use the combined `provider/model` selector and record exactly the last two settings as agent kwargs. The contract accepts nested model names. These settings document the adapter request. The protocol cannot verify how a remote provider interpreted them. Never include credentials in an actor declaration or job options.

Run each externally authorized batch in the schedule under `jobs/ACTOR/REPEAT/JOB`, with one trial per project and concurrency one. There is no provider invocation in the planning or import commands. No live adapter has been exercised on this protocol. All arms use the same five-minute wall limit, CPU, memory and one final artifact. Token counts and costs are reported only where supplied, with coverage. The protocol does not enforce token parity.

Missing, runtime-error and budget-exhausted trials each have a separate count. Even if the harness graded a provisional file at timeout, an agent deadline takes precedence here. Invalid submissions and measured failures count as failed tasks. All three statistics are macro-averaged over boards with complete grades for every arm. Lower and upper bounds use all planned boards by assigning ungraded trials zero and one respectively. An empty paired set yields null. Any disagreement with the analytical model is shown alongside the native results and needs review.
