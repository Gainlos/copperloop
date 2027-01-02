# Review one change to a T00 design

The local `revision` command stages **one proposed routing change per run**. It checks the first draft and candidate in separate temporary KiCad 10 projects. An operator can inspect the exact change before choosing what to export. All exports go to fresh directories. Keep those directories separate from the source and run trees.

The example uses a **scripted development control**. It repairs the public T00 short by supplying a known clean routing. It measures neither autonomous model performance nor AC compliance. No model, private work order or network access is needed.

## Review, decide and restore

Start in a shell with CopperLoop and KiCad 10 on `PATH`.

```sh
workspace=$(mktemp -d)
copperloop workbench fixtures --out "$workspace/cases"
draft="$workspace/cases/short"
design="$workspace/cases/clean/design.json"
run="$workspace/review"
copperloop revision stage "$draft" "$design" --out "$run" --ttl-seconds 900
cat "$run/proposal.json"
```

Inspect `before.issues`, `after.issues`, `changes` and `blockers` alongside the files in `original/` and `candidate/`. The first draft routes a back-layer ground trace across the plated VIN pad R2.1. The candidate moves the trace clear. A second example uses `cases/clearance` and a third uses `cases/open`. Use a separate workspace for each run.

If the change is acceptable, enter the **approval_sha256 printed by stage**. Retain it separately from the run. It is the SHA-256 of the exact bytes of `proposal.json`. A fresh nonce and expiry bind the approval to one run.

```sh
printf 'Reviewed fingerprint > '
read -r approval
copperloop revision decide "$draft" "$design" "$run" \
  --approve "$approval" --out "$workspace/export"
```

To decline, use `--reject` in place of `--approve "$approval"` in that decision. Use `--kit KIT` on both `stage` and `decide` to validate an exported public T00 kit as well. Without this option both commands use the installed public kit.

After adoption, the following command materializes the approved first draft again. The recorded original remains available even if the candidate or live files have disappeared.

```sh
copperloop revision revert "$run" --approve "$approval" --out "$workspace/restored"
diff -r "$draft" "$workspace/restored"
```

## Decision rules

The T00 adapter accepts a four-file delivery and a single candidate `design.json`. The trusted writer regenerates all candidate artifacts. A fresh preflight checks source and BOM consistency, ERC, DRC, connectivity and schematic parity. The proposal binds each artifact hash, public kit, KiCad version, evidence digests, diagnostic details, track lists, policy, nonce and expiry. Only routing changes are eligible. Changing a component value, pin assignment or placement blocks adoption. An already clean first draft, unchanged board or candidate with outstanding findings also blocks adoption.

On `decide`, both preflights run again. The adapter checks for input drift during inspection and the decision compares the complete proposal and archived bytes. The default approval window is 900 seconds, configurable from 1 to 86,400 seconds. The clock is checked after reinspection. Rejecting or letting the window expire keeps the first draft. An approved rollback remains available after the approval window closes.

| Operation | Status | Export | Exit |
|---|---|---|---|
| Stage | pending | Both snapshots for review | 0 |
| Stage | blocked | Both snapshots and reasons | 1 |
| Decide | adopted | Candidate | 0 |
| Decide | rejected, expired or blocked | First draft | 1 |
| Revert | reverted | First draft | 0 |
| Invalid inputs, stale evidence, duplicate operation or execution error | error | No valid export | 2 |

An exclusive claim reserves each decision and rollback. A completed `decision.json` or `reversion.json` follows successful readback of the exported files. An interrupted write can leave a claim and partial output. Discard that output and start a fresh review. Neither the digest nor the local claim authenticates an operator or enforces a budget across copied or deleted run directories. Keep the run under the operator's control. A formal harness must separately enforce the attempt budget.

## Integrating another public task

An adapter constructs a fresh [Review](../../../src/copperloop/revision/core.py) for each stage and decision. Supply the complete original and candidate file maps, public constraint and tool fingerprints, deterministic diagnostics with `status` equal to `clean` or `issues`, the change summary and policy blockers. Exclude local paths and run timestamps from these fields. Supply any local source directories through `protected` only. The core accepts nested relative artifact names, validates the snapshots, selects the export and restores the original independently of the adapter. See the [T00 adapter](../../../src/copperloop/revision/t00.py) and [regression tests](../../../tests/test_revision.py).
