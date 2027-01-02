# From a failed attempt to an engineering decision

**Which problems could a preflight check have flagged?** We applied the existing geometry checks to the [archived ECO experiment](../../eco/study/README.md). Across 72 distinct work-order and decision combinations, the checks flagged 50 of 54 failures and none of the 18 passes. Four failures reached checks that local pad and track geometry alone did not settle.

This is a retrospective analysis on three development projects. The flags were computed after the study. They did not appear in the model's original feedback. No model was called for this analysis.

[中文说明](../../zh.md) · [Four-hour plan](PLAN.md) · [Frozen v1 contract](../v1/CONTRACT.md) · [Original ECO observations](../../eco/study/summary.json)

## Reproduce

Run from the repository root after `uv sync --locked`. Each destination must be new. The offline commands use the archived measurements. They need neither KiCad nor credentials.

```sh
out="$(mktemp -d)"
uv run --frozen copperloop eval diagnose docs/eco/study/summary.json --out "$out/eco"
uv run --frozen copperloop eval diagnose docs/evaluation/v1/controls.json --out "$out/controls"
uv run --frozen copperloop eval diagnose docs/evaluation/v1/h2.json --out "$out/h2"
echo "$out/eco/index.html"
```

The commands write a standalone HTML report and `evidence.json`. Open a report locally, search by task or network, and expand a row. A link such as `eco/index.html#record-36` identifies an entry in the generated report. JSON pointers such as `/rows/35/attempts/0` identify zero-based positions in the original file. An unrun slot has no source row.

For a fresh comparison, first populate the pinned source cache if needed (`uv run copperloop eval fetch` requires network access). Then use KiCad CLI 10.0.8. No model credentials are needed.

```sh
uv run --frozen copperloop eval audit --out "$out/native.json"
uv run --frozen copperloop eval audit-diff docs/evaluation/v093/audit.json "$out/native.json" --out "$out/audit"
uv run --frozen copperloop eval replay docs/evaluation/v1/controls.json --out "$out/control-replay.html"
uv run --frozen copperloop eval replay docs/evaluation/v1/h2.json --out "$out/h2-replay.html"
uv run --frozen copperloop eco replay docs/eco/study/summary.json --out "$out/eco-native"
```

ECO replay additionally needs the `orbit`, `flight` and `rp2040` board sources. See the [original setup](../../eco/study/README.md#reproduce). A failed audit may still write measurements. Retain that file and run the comparison to inspect the discrepancy.

## Evidence and denominators

The 144 ECO sessions contained 288 submissions. Of these, 76 lacked a valid collinear extension and 12 had no A* route. The remaining 200 received a grade, including 44 requests for human review. There were 84 accepted edits and 29 justified reviews. Fifty sessions passed immediately and 63 recovered, for 113 accepted sessions. The other 31 consist of 27 with all three submissions used and four that ended with a submission left. The archive does not record why those four ended.

| First unsuccessful submission | Sessions | Later passed |
|---|---:|---:|
| Collinear extension unavailable | 48 | 33 |
| Multiple failed checks | 18 | 15 |
| Unjustified review request | 15 | 9 |
| Locked geometry | 6 | 4 |
| Copper changed outside the window | 5 | 1 |
| No local route | 2 | 1 |
| **Total** | **94** | **63** |

The table assigns each session to a single initial outcome. All failing gates stay attached to the attempt. A missing measurement is null. A review can satisfy the task without modifying copper. No field claims that the agent understood a constraint.

### What the geometry screen missed

[Preflight](../../../src/copperloop/eco/preflight.py) reads the public observation and proposed operation. We compare its conflicts with the independent submission result. Deduplication follows native replay and preserves edit order. A different order can affect sequential A* routing. The two rows below use the same evidence.

| Unit | Flagged failure | Missed failure | Flagged pass | Clear pass |
|---|---:|---:|---:|---:|
| All submissions | 156 | 19 | 0 | 113 |
| Distinct work order and ordered decision | 50 | 4 | 0 | 18 |

- **E01**, `/rows/0/attempts/0` and `/rows/0/attempts/1`. Both rerouting orders passed DRC and connectivity. Each changed 0.062509565 mm² of fill outside the permitted window against a 0.001 mm² limit. All 16 occurrences have identical grade records. They represent two decisions on one order.
- **E09**, `/rows/69/attempts/1`. Both old traces still contacted their pads. Keeping both failed the route geometry check.
- **E08**, `/rows/101/attempts/0`. Three checks failed together, including five DRC errors and one open. It counts as one failed decision.

The preflight filter therefore cannot replace independent grading. A natural follow-up is to freeze unseen orders with known passing alternatives and test whether a pre-submission refill preview catches changes outside the edit window without rejecting legal edits. Keep preview budget, public inputs and model settings fixed across arms.

### Reconstruct one correction

On E09, repetition 1 with Skill and detailed feedback (`/rows/35`), moving R6 left the frozen net touching its copper. Requesting review failed the conflict check. The second attempt preserved the frozen net but could not extend the LED trace in a straight line. The third preserved the same net and rerouted the LED. The board passed with a score of 96.985. The report keeps each original reply separate from the later geometry screen.

### How much does one board matter?

Each pair shares a work order, repeat number and Skill setting. There were 17 wins for detailed feedback, four losses and 51 ties. The final pooled difference was +18.056 percentage points. The first attempt differed by −2.778 points before feedback could have acted.

| Omitted board | Pairs left | Wins | Losses | Ties | Final difference, pp |
|---|---:|---:|---:|---:|---:|
| flight | 64 | 16 | 4 | 44 | +18.750 |
| orbit | 32 | 6 | 2 | 24 | +12.500 |
| rp2040 | 48 | 12 | 2 | 34 | +20.833 |

These are sensitivity checks on a reused development suite. The runs have independent sampling and shared geometry. Three boards do not support a population confidence interval or a general causal claim.

## Coverage in v1

The [controls](../v1/README.md) cover 36 sessions and seven distinct routes. Thirteen sessions exhausted the submission budget. Four submissions failed basic gates and nine exceeded the reference-plane gap limit. A measured gap alone cannot override an earlier failed gate.

The [H2 archive](../v1/H2.md) contains 12 local controls plus 13 of 48 planned model sessions. Four submitted and passed. Nine hit an output limit without submitting, including five without an action. The remaining 35 were never dispatched. Neither the 12 controls nor the 35 unrun slots enter the observed model denominator. Runtime failures without a submission have no board verdict. The inspector cannot infer a planning mistake or rank the models.

## Grader regression boundary

`audit-diff` aligns [19 reviewed cases](../../../src/copperloop/evaluation/grader_cases.json) by ID. It checks the fixture digest, board identity, reported path where available, labels, KiCad version, verdicts and totals. Each candidate also gets an independent consistency check against the current policy. Invalid and unmeasurable paths lack some of this evidence. The historical archive does not contain a digest of every submitted board. Native replay is the way to reproduce the actual geometry.

The 7 passing and 12 failing labels matched the new run. Seventeen cases include a map label. Five old-map warnings disappeared on those cases. Three of those five are passing routes. The other two fail the gap limit for a different reason.

| Simulated change to the baseline decision | Newly incorrect labels |
|---|---:|
| Ignore excessive reference gaps | 4 false accepts |
| Require exactly zero gap within tolerance | 2 false rejects |
| Ignore an isolated DRC failure when the gap is within limit | 3 false accepts |
| Treat merged-map overlap as a rejection gate | 3 false rejects |
| Report projection failures as basic failures | 4 wrong reasons |

These are offline changes to decision rules on recorded measurements. Cases can trigger more than one probe. No board is modified by a probe, and no new experimental success rate can be inferred from this fixture coverage.

## Interface

- `eval diagnose SUMMARY --out DIR` supports `copperloop-eval-1.0.0` and `eco-ablation-0.7.2`. Each archive goes through its original validator. A valid diagnosis can contain failed sessions.
- `eval audit-diff BASELINE CANDIDATE --out DIR` accepts two `copperloop-grader-audit-0.9.3` archives. Exit 0 means matching runs and a clean candidate. Exit 1 means changes or candidate discrepancies, with evidence written. Exit 2 means invalid input, an incompatible comparison or output error.
- The output format `copperloop-diagnosis-1` includes source file names and SHA-256 digests, the input protocol, evidence tier, summary and entries. Paired studies keep schedule slots separate from archive indices. ECO studies include per-arm counts, first-failure recovery, matched comparisons, retrospective conflicts and the first source occurrence of each ordered decision. Audit reports include separate before and after observations and the cases caught by each probe.
- File digests identify bytes. They do not authenticate an archive, prove that a provider ran a model, or independently confirm physical measurements. Geometry checks do not simulate circuit behavior.
