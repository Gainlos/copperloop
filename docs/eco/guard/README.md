# Can an ECO agent correct a rejected decision?

A geometry guard stopped three proposals in **108 live sessions**. All three agents
changed their own decisions and passed on their next submission. A second experiment
gave **30 fresh sessions** the same five historical mistakes to correct.

[中文说明](../../zh.md) · [Main archive](summary.json) · [Statistics](statistics.json) ·
[Guard implementation](../../../src/copperloop/eco/guard.py) · [Work orders](../orders/)

![E02 showing a rejected keep decision followed by a passing correction](report.png)

## Three policies

Every agent must first call `inspect_eco` and `check_eco_geometry`. All receive the same
[public geometric measurements](../preflight/README.md), including the pad contact,
forward extension, lock and freeze predicates. The model chooses the edits, routing order
or review request. The host never substitutes an action.

| Policy | What the model can propose | What happens on a conflict |
|---|---|---|
| `facts` | Standard `submit_eco` schema | The host attempts the proposal and reports the build failure or independent grade. |
| `intercept` | Same schema | The host returns the conflicting networks, reason codes and remaining budget before editing the board. |
| `mask` | The MCP server derives allowed actions separately for each net and limits review eligibility. | The same host check catches out-of-domain calls even when the client ignores the schema. |

The guard rejects keeping copper that would lose contact, extending a terminal in the
wrong direction, changing a locked segment or frozen network, and requesting review
without a frozen-net disconnection. Constraints come solely from the original work
order and public observation. They cannot certify a route, predict refill changes or
replace DRC. The mask allows either routing order and all locally admissible actions.
When a moved pad loses contact with a frozen network, the only admissible decision
is a no-change review of that network.

For example, on E02 the moved cathode pad has a 1.4375 mm gap. The agent initially
tried to keep its track. The host returned the following response.

```json
{
  "passed": false,
  "remaining": 2,
  "issue": "geometry_rejected",
  "conflicts": {"Net-(D1-K)": ["no_contact"]},
  "executed": false,
  "next_step": "Revise the conflicting actions using the measured geometry and submit a new decision."
}
```

The agent rerouted that net, extended the other one and passed with **91.891 points**.
The rejection produced no board, DRC report or numerical grade.

## Autonomous decisions

Each of the nine orders on three routed boards ran four times per condition.
The host rotated the launch order of the three policies within each order and repetition.
All policies used the same prompt, DeepSeek Flash, detailed verifier feedback, A* router
and KiCad 10.0.8. Each session had at most seven model requests, six completed tools,
18,000 tokens and 150 seconds. Three distinct proposals were allowed, including rejections.
A malformed or duplicate call could trigger a tool retry within the model budget.
Every execution started from the original board.

| Policy | First pass | Final pass | Conflicts / proposals | Blocked | Graded | Mean tokens |
|---|---:|---:|---:|---:|---:|---:|
| Facts | 34/36 | 35/36 | 2/39 | 0 | 39 | 5,958 |
| Intercept | 33/36 | 36/36 | 2/39 | 2 | 37 | 6,036 |
| Mask + intercept | 33/36 | 36/36 | 1/39 | 1 | 38 | 5,957 |

- Interception caught disconnected tracks on E02 and E06. On E03 the masked agent
  still requested an unavailable review. The guard rejected it and the agent
  resubmitted a legal extension and reroute.
- The only failed session was E01, repetition 3, in the facts group. Two proposals
  exceeded the outside-fill limit and one kept disconnected copper.
- All three groups completed eight justified reviews. Successful physical repairs
  numbered 27, 28 and 28 respectively. No session ended with a model error.

First-pass rates use the first proposal, including a blocked one. A conflict counts once
per proposal even when it affects both nets. The dashboard separates proposals,
execution attempts, build failures, board grades and agent errors. A correction opportunity
requires a rejection with at least one slot left. The next proposal can clear the local
checks and still fail the independent grade.

## Matched recovery

[Recovery archive](repair/summary.json) · [Statistics](repair/statistics.json) ·
[Dashboard preview](repair/report.png) · [Fixture code](../../../src/copperloop/eco/handoff.py)

Only three spontaneous rejections occurred, so a follow-up probe tested recovery from
identical starting mistakes. The five chosen decisions cover all five conflict types.
Their source coordinates refer to the [v0.7.3 archive](../preflight/summary.json), counting
from one. The runner reconstructs the decision and regenerates its feedback from the
pinned board once per policy. It never gives a model the historical solution.

| Order | Old policy | Repeat | Proposal | Problem |
|---|---|---:|---:|---|
| E01 | off | 1 | 1 | Invalid extension direction |
| E02 | required | 2 | 1 | Keep disconnected tracks |
| E03 | off | 1 | 1 | Remove locked copper |
| E07 | off | 4 | 2 | Reroute a frozen net |
| E09 | optional | 1 | 1 | Unsupported review |

The fixture uses the first submission slot. Each new agent sees the previous decision
and its outcome, inspects the board, checks geometry and has two fresh proposals.
The facts arm receives execution feedback. Both enforcement arms receive the same
structured rejection. Two repetitions per order yield ten independent sessions per
policy. Counts below exclude the fixture. The initial proposal and each condition's
feedback are available under `cases[order].handoffs`.

| Policy | First correction passed | Final pass | New proposals | Blocked | Mean tokens |
|---|---:|---:|---:|---:|---:|
| Facts | 8/10 | 10/10 | 12 | 0 | 6,887 |
| Intercept | 10/10 | 10/10 | 10 | 0 | 6,667 |
| Mask + intercept | 9/10 | 9/10 | 11 | 1 | 6,667 |

Both facts sessions on E03 tried to keep a disconnected trace before correcting it.
On E09 the masked agent kept both traces, failing route geometry. Its last proposal
changed the frozen network and was blocked. No correction slot remained.

**Interpretation.** Host-side validation caught conflicts even with a narrowed schema.
The interceptor alone is a reasonable starting point for this dataset. Its final advantage
over the facts policy in the main run was one session. The recovery set was deliberately
selected after seeing few natural conflicts. The boards overlap, samples have no shared
random seed, and only one model was tested. Keep these two experiments separate.

## Offline checks and reproduction

The regression suite also applies the guard to 440 previous proposals from v0.7.2 and
v0.7.3. It flags 201 of 227 failures and allows all 213 successes. Those are historical
checks on related boards. They provide no additional live agent samples. Tests enumerate
180 ordered edits and review proposals across the nine orders to check agreement between
the advertised per-net domains and the host guard for well-formed decisions.

From the repository root, install Python 3.11+ and uv. These reports need no credentials,
KiCad installation or board downloads. Open the printed HTML paths.

```sh
uv sync --locked
uv run copperloop eco report docs/eco/guard/summary.json
uv run copperloop eco report docs/eco/guard/repair/summary.json
uv run pytest -q tests/test_eco_guard.py
```

With KiCad CLI 10.0.8, fetch the original projects once and replay without model calls.
Replay reconstructs observations, verifies rejections, regenerates the recovery inputs,
and measures each distinct ordered decision once per board and order. The two replays
matched all 114 and 32 executed proposals respectively, plus four host rejections.

```sh
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/guard/summary.json
uv run copperloop eco replay docs/eco/guard/repair/summary.json
```

These commands start **108 and 30 new billable sessions**. The published runs were
launched through dsh. Use `--dsh` to read its local credentials, or omit the flag
and set `DEEPSEEK_API_KEY`. Add `--case E09` for one order. A live command exits
with status 1 after writing the report if any session has an execution error.

```sh
uv run copperloop eco guard --repeats 4 --jobs 3 --dsh
uv run copperloop eco guard --repair --repeats 2 --jobs 3 --dsh
```
