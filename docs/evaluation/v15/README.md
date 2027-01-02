# Can a participant recover the component roles by inspecting the board?

[Preregistered contract](PLAN.md) · [Four project briefs](../v14/README.md) · [Control table](controls/summary.json) · [Tool events and native measurements](controls/sessions.jsonl)

The four development PCBs are unchanged. Only the names visible over MCP differ. Each session starts with the same public bench specification, two submissions and twelve tool calls, including submissions. Each proposal applies to the original project. A fresh KiCad check and ngspice measurement follow valid submissions.

| Deterministic control | Named, first → final | Aliased, first → final | Interpretation |
|---|---|---|---|
| Replay | 4 → 4 | 0 → 0 | Intentional leakage probe. The known answer uses stale references in the second view. |
| Local | 0 → 0 | 0 → 0 | Resolves the parts but stops after a failed local selection. |
| Inspect | 4 → 4 | 4 → 4 | Reads connections and optimizes the full bench before submitting. |
| Repair | 0 → 4 | 0 → 4 | Tries the same local selection and switches to joint optimization on a failed gate. |

Each cell has four sessions. The run recorded 196 tool calls and 40 proposals. Four invalid references stopped before physical execution. The other 36 proposals produced native evidence. Twelve policies stopped after a failed first proposal. No session ran out of budget or encountered an engine error.

The eight recoveries follow a scripted decision rule. The strong solver already succeeds on its first submission. This study cannot show whether detailed feedback causes an improvement. No model was evaluated. Aliasing tests dependence on names, not generalization. It keeps port identifiers, test-source labels, passive types, stock values, the public project identity and connectivity. Aliases are deterministic and reversible with access to the source. The local MCP server limits exposed data through its interface. The in-process controls do not constitute a security sandbox.

## Replay offline

From a checkout with the locked dependencies, choose a fresh report file.

```sh
uv run --frozen copperloop inspect check docs/evaluation/v15/controls
uv run --frozen copperloop inspect report docs/evaluation/v15/controls --out runs/receiver-sessions.html
```

Select a board, view and policy in the matrix. The first failed submission is selected automatically. The trace shows arguments, observations, budgets, failed gates and the corresponding native grade digest. The compact checker replays deterministic policy inputs, recalculates numerical gates, checks known analytic predictions and reconciles the summary. It trusts archived observations and recorded measurements. Checksums detect drift and do not authenticate the author.

## Rebuild with native engines

Run inside the [pinned image](../../../Dockerfile.kicad) with access to the unmodified KiCad demo tree. Each output directory must be new.

```sh
copperloop inspect study --workers 2 --out /tmp/study
copperloop inspect audit /tmp/study --out /tmp/verified
copperloop inspect report /tmp/verified --out /tmp/replay.html
```

The study uses an MCP client and server over in-memory streams. The raw audit checks each response against the original board, checks submitted changes, hashes, saved netlists and native reports and recomputes outcomes. Only a new study reruns the engines. Session timings and evidence digests can vary between runs. Keep the original KiCad projects, generated project copies and private grades local.

## External clients

Launch one fresh stdio server for each session, for example `copperloop inspect serve N01 --view aliased --out /tmp/n01-session`. Read the JSON resource `copperloop://task/requirements`. Call `connections(reference, pin, offset?)` and `component(reference, offset?)` with the current identifiers. A non-null `next` is the next offset. A `submit_changes` call takes a single `changes` object mapping references to exact stock labels. Invalid maps consume an attempt. The server accepts no file paths as tool arguments. A passing submission closes the session. The external smoke test spawns a separate process and repeats a two-step N01 repair. The control archive checker is specific to the four declared policies and does not score arbitrary external traces.
