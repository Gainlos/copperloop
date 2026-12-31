# Evaluation protocol · v0.9.2

This is the opt-in v0.9.2 evaluation protocol. It introduces no default live path and changes no existing snapshot.

## Scope and admission

The cohort is core4 only: DeepSeek, Qwen, GLM, and MiniMax. RedAtlas is excluded. Each admitted model needs an actual, successful E14 preflight that executes both `inspect_window` and `propose_route`; catalog presence alone does not admit a model.

## CLI

The plan is offline. Both preflight and run make paid requests. Use fresh output directories.

```sh
uv run copperloop eval plan --live --profile 20k --out runs/20k-study
uv run copperloop eval preflight --live --profile 20k --out runs/check
uv run copperloop eval run --live --profile 20k --preflight runs/check --out runs/20k-study --jobs 4
```

`run` requires the matching preflight directory completed within the last hour. Each preflight is limited to two calls per model. Failed model checks exclude that lane. A shared fault blocks the whole study. A started study directory cannot be resumed or overwritten.

## Budgets and measurement

The per-request timeout is 360 seconds. The 20k profile sets `max_tokens` to 20,000 per Messages response. That limit includes provider reasoning tokens; it does not guarantee separate or visible thinking. Before starting any next action, enforce the 24,000 reported-token threshold. Retain the 4-action/2-submission budget, the same proposals and scorer, three repeats, and the planned 12 controls plus 144 model sessions.

## Execution and faults

Use isolated lanes per model, with sessions serial within each model. HTTP 401, 403, or 429 stops all new dispatch. Other HTTP faults stop that model only. Two consecutive sessions with a runtime error or an exhausted budget and zero submissions halt that model. A runtime error counts even after an earlier submission. Malformed provider envelopes stop that lane immediately. A scored geometry failure is not a runtime fault.

## Reporting

Never treat a missing session as failed or completed. Keep partial results separate from full rates.
