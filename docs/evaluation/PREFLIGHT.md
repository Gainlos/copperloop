# Five-model MCP preflight · v0.9.1

**The gate stayed closed.** Four of the five configured models completed both MCP calls on the E14 development board. RedAtlas returned HTTP 502 on its first request. No formal study session ran.

[Sanitized preflight receipt](preflight/summary.json) · [Previous study](RESULTS.md) · [Evaluation protocol](README.md)

## Observed run

The preflight completed on 2026-12-30 at 11:35 UTC. The host sent nine inference requests in total. The eight successful responses reported 5,503 input and 390 output tokens. The 502 response carried no usable usage record. These counts exclude any charges the provider did not report.

| Model | Inspect both maps | Request a route | Reported input / output tokens |
| --- | --- | --- | ---: |
| deepseek-flash | Verified | Verified | 1,027 / 104 |
| qwen4-max | Verified | Verified | 1,723 / 53 |
| glm-5.4 | Verified | Verified | 1,272 / 148 |
| MiniMax/MiniMax-M4 | Verified | Verified | 1,481 / 85 |
| RedAtlas1.2-27B-Instruct | HTTP 502 | Skipped | Unknown |

The local web profile and the provider's read-only model catalog both listed all five IDs. Catalog presence does not establish availability for inference. The cause of the 502 remains unknown. No model was substituted and no failed request was retried. Check deployment health before authorizing another live check.

For this run the host prompted each model to emit the exact JSON action for `inspect_window` with area `both`. It dispatched that action through a real in-process MCP connection, compared the returned maps with the E14 view and passed the maps to the same conversation. The model then had to emit `propose_route` with no arguments. The host compared the MCP reply with the deterministic solver's output. No route was submitted or graded. A pass shows that this prompted JSON exchange and host dispatch worked. It does not measure autonomous tool selection, native vendor function calling or routing skill.

The previous study sent explicit reasoning effort and capped responses at 1,900 tokens. This check omits the optional effort field, records `provider_default` in the manifest and allows up to 6,000 output tokens per request. Both settings changed together, so the outcomes cannot identify either setting as the sole cause of improvement.

## Operator workflow

Local planning is offline. The following commands only print the registry and write a study plan. The original `eval plan --live` without `--calibrated` remains available to reproduce the archived v0.9.0 manifest. The old paid execution path is disabled.

```sh
uv run copperloop eval list
uv run copperloop eval plan --live --calibrated --out runs/planned-091
```

An authorized live preflight needs the pinned E14 input, KiCad CLI 10.0.8 and the configured web profile. The following preflight command incurs provider usage and requires a fresh output directory.

```sh
uv run copperloop eval fetch --case E14
uv run copperloop eval preflight --live --out runs/check
```

The check makes at most ten inference requests. The first failed model stops further checks and returns a nonzero exit code. The directory retains the plan, normalized actions, tool results, allowlisted transport metadata, a summary and a final gate decision. Incomplete traces, unexpected actions, altered maps, incorrect proposals, missing usage, mismatched model identities, non-200 responses and incomplete generations block the study. Credentials, free-form replies, hidden reasoning and error bodies stay out of the records.

Only a successful check of **all five models** permits a separately authorized study. The following example fetches the remaining inputs and starts the paid matrix. Use a fresh study directory. The CLI does not chain these commands automatically.

```sh
uv run copperloop eval fetch
uv run copperloop eval run --live --preflight runs/check --out runs/study
```

Every live start or resume checks that the completed preflight is less than one hour old, matches the current plan and includes the five verified pairs of actions and response records. The host regenerates reference outputs from trusted E14 inputs. This is a local consistency check. The public summary alone cannot unlock a run. Keep the original preflight directory in a trusted workspace.

## Circuit breaker

Paid sessions run one at a time even with a higher `--jobs` value. Local-only runs retain parallel execution. The breaker ignores deterministic controls and stops the whole live queue under any of these conditions.

* An HTTP 4xx or 5xx error, authentication failure or malformed transport response occurs.
* The same model has two consecutive runtime failures or sessions that exhaust the budget without a submission, even with other models interleaved.
* Four such failures occur in the latest five live sessions across models.

A missing text block on HTTP 200 counts toward the repeated-failure thresholds. A scored submission that misses a geometric target is an ordinary benchmark result. The triggering session is retained before the run stops. An interrupted run has no complete study summary. The CLI saves `breaker.json`, exits with failure and refuses to resume a tripped run. It also reconstructs breaker state from the ordered records to catch a missing marker. After diagnosing an incident, use a new authorized preflight and a new study directory.

The [regression tests](../../tests/test_eval_preflight_evidence.py) use mocked HTTP replies and real in-process MCP calls. They exercise a five-model success, failure on the first and last models, tampered or expired evidence and a 502 immediately after admission. No CI test calls a paid provider.
