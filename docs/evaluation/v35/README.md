# Does a larger output budget help a PCB agent?

[中文摘要](../../zh.md) · [Protocol](PLAN.md) · [Trial results](summary.json) · [Simulator diagnostics](audit.json) · [Original H02 diagnostics](legacy.json)

**Full acceptance rose from 8/24 to 15/24 to 18/24** across the three requested ceilings. The largest gain occurred between 20k and 40k. At 80k only three sessions generated over 40k tokens. Of six changes from non-pass at 40k to pass at 80k, only one actually used more than 40k. Changes in sampling, choice of circuit and provider behavior remain possible. The study cannot isolate hidden reasoning or show that every improvement required longer output.

| Output cap | Delivered | Full pass | Output limit | Invalid arguments | KiCad failure | Simulator error | Median seconds | Reported tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| 20k | 10/24 | 8/24 (33.3%) | 13 | 1 | 1 | 1 | 142.0 | 544,010 |
| 40k | 18/24 | 15/24 (62.5%) | 3 | 3 | 1 | 2 | 154.4 | 716,505 |
| 80k | 21/24 | 18/24 (75.0%) | 1 | 2 | 1 | 2 | 179.6 | 754,005 |

All 133 formal requests reported usage, totaling 2,014,520 input and output tokens. No timeout, transport failure, guard stop or unrun slot occurred. Of 49 submitted designs, three failed physical checks, five had no electrical verdict and 41 passed. The 20k group included two passing sessions longer than 240 seconds, so its matching aggregate score in v1.1.1 is coincidental. The [old study](../v34/README.md) and new 20k group use different sessions and time constraints.

| Model | H01 20k | H01 40k | H01 80k | H02 20k | H02 40k | H02 80k |
|---|---:|---:|---:|---:|---:|---:|
| deepseek-flash | 1/3 | 3/3 | 3/3 | 1/3 | 1/3 | 3/3 |
| qwen4-max | 1/3 | 2/3 | 3/3 | 2/3 | 3/3 | 1/3 |
| glm-5.4 | 1/3 | 2/3 | 2/3 | 2/3 | 1/3 | 2/3 |
| MiniMax/MiniMax-M4 | 0/3 | 1/3 | 2/3 | 0/3 | 2/3 | 2/3 |

- H01 improved from 3 to 8 to 10 successes out of 12. H02 moved from 5 to 7 to 8. Across eight model–product groups, 6, 8 and 8 groups passed at least once. Only 0, 2 and 3 groups passed all three repeats.
- All six argument failures occurred with GLM. The 20k physical failure involved crossing copper and a short. The 40k failure involved clearance. At 80k an open connection remained. The verifier gave none of these three designs an electrical verdict.
- Five H02 submissions encountered the same DC floating-node warning as in the historical audit below. Two were from DeepSeek at 40k. The other three were from Qwen at 20k and 80k. In both temporary shunt tests, four designs yielded 204 measurements each and one yielded 396. No threshold crossings or out-of-bounds observations occurred. None was upgraded to pass.

| Lower → higher cap | Higher only passes | Lower only passes | Same binary result | Higher-only passes using more than lower cap |
|---|---:|---:|---:|---:|
| 20k → 40k | 9 | 2 | 13 | 3 |
| 20k → 80k | 12 | 2 | 10 | 7 |
| 40k → 80k | 6 | 3 | 15 | 1 |

The observed 80k arm used 5.2% more tokens than 40k with a 16.3% longer median session. The lowest observed token count per accepted design was at 80k (41,889 versus 47,767 at 40k and 68,001 at 20k, including unsuccessful sessions). This comparison is sensitive to small denominators and simulator errors. It cannot predict provider costs.

## Design and limits

The [preregistration](PLAN.md), [machine-readable plan](plan.json) and [admission receipts](admission.json) bind the comparison to the previously issued H01 and H02 kits. Both are synthetic and share a three-terminal carrier. This follow-up measures sensitivity to a system setting on these products. The 72 sessions do not constitute 72 independent products. The [first study](../v34/README.md) remains a separate record.

Each of the four model IDs ran three new cold starts per product at each cumulative output limit. Order rotates across repeats. All model conversations start with the same v1.1.1 system message and the corresponding kit. The agent selects components, nets, locations and tracks. A bounded writer exports the schematic, board, BOM and source. Permissions include four optional previews and one final submission in at most five requests. There is no grading feedback, retry, file access, web, external solver or prior answer. The two [deterministic controls](../v34/summary.json) have no generation budget. Their twelve existing results are shared context and excluded from all new denominators.

The earlier 240-second deadline and 40,000-token combined guard would confound the cap comparison. All three new arms use the same 1,200-second deadline and 250,000-token pre-dispatch guard. A final input could overshoot the guard. One session per model runs concurrently across four independent lanes. HTTP 401, 403 or 429 halts new sessions globally. Two consecutive runtime errors stop that model. T00 verified native tool use at each requested limit in 12 separate requests totaling 11,850 reported tokens. Exact model snapshots, cache behavior and hidden reasoning costs are unavailable.

The primary score is full product acceptance after the unchanged KiCad 10.0.8 and ngspice 44.2 checks. The host verified session hashes, the cap remaining before each call, exact preview responses and the four delivery hashes before opening the grading phase. The [replay receipt](replay.json) binds two offline summaries and two sensitivity runs to the same hashes. A reserved session cannot be resent by resuming its directory.

Individual pass@1 is successes divided by three in one model–product–cap group. Pass@3 and pass^3 indicate at least one success and three successes. All three rates are withheld for incomplete groups. Pair indices match the model, product and repeat. They do not fix random seeds. Report higher-cap wins and losses separately because net rates can mask changes in both directions. These are descriptive comparisons. Reported tokens come from request receipts, not invoices.

## What went wrong in the original H02 simulations?

The [historical audit](legacy.json) checked s02 and s24 against their v1.1.1 hashes, regenerated the decks from KiCad readback and reproduced the warnings with unmodified inputs. Each circuit had an internal node without a DC path to an externally referenced terminal. Both logs contained a singular-matrix warning. The original verifier rejects any warning and records a runtime error.

For diagnosis only, temporary copies added a 1 TΩ and then a 10 TΩ shunt to ground at each such node in each simulated corner. Each run returned 204 measurements per submission without warnings. All measurements agreed on the side of each acceptance threshold with independent nodal analysis of the unmodified circuit. The largest absolute differences were about 1.07 × 10⁻⁸ V and 1.07 × 10⁻⁹ V respectively. This supports a DC operating-point explanation under the benchmark's ideal AC assumptions. Adding a resistor changes the simulated circuit. The experiment gives no manufacturing or DC-stability guarantee and the two original scores remain unchanged.

## Verify the public record

Run from the project root. The viewer is a self-contained Chinese HTML file. Use a new destination for each export.

```sh
uv sync --locked
uv run --frozen copperloop budget check docs/evaluation/v35 --lock docs/evaluation/v33/lock.json
uv run --frozen copperloop budget report docs/evaluation/v35 --lock docs/evaluation/v33/lock.json --out runs/budget.html
```

Public review checks the [results lock](results.lock), frozen tool contract and source digests, recorded gates, call accounting, paired outcomes and sensitivity receipts. It trusts the recorded raw evidence hashes. It neither reruns native simulation nor contacts the model provider. The locks are local commitments without third-party timestamps. No product briefs, raw designs, provider messages, keys or simulator decks are published.

## Private regrading

The original operator can use the closed local sessions and existing issued kits. Set `KITS`, `SESSIONS` and `PRIVATE` to local paths outside the repository. Use the original numerical environment for exact preview replay, and a new output directory.

```sh
docker build --platform linux/amd64 -f Dockerfile.kicad -t copperloop:1.1.2 .
uv run --frozen python ci/cohort_native.py --image copperloop:1.1.2 --out "$PRIVATE/regrade" \
  budget score docs/evaluation/v35 --lock docs/evaluation/v33/lock.json \
  --kits "$KITS" --sessions "$SESSIONS"
cmp "$PRIVATE/regrade/summary.json" docs/evaluation/v35/summary.json
mkdir -m 700 "$PRIVATE/diagnostics"
docker run --rm --platform linux/amd64 --network none --cap-drop ALL --user "$(id -u):$(id -g)" \
  --security-opt no-new-privileges:true --entrypoint copperloop \
  -v "$KITS:/kits:ro" -v "$PRIVATE/regrade:/grades:ro" \
  -v "$PWD/docs/evaluation/v35/summary.json:/record.json:ro" \
  -v "$PRIVATE/diagnostics:/results" copperloop:1.1.2 budget diagnose \
  --kits /kits --grades /grades --summary /record.json --out /results/recheck.json
cmp "$PRIVATE/diagnostics/recheck.json" docs/evaluation/v35/audit.json
```

The separate `probe` and `run` commands require explicit live opt-in. Do not issue the products again. Inspecting private answers or tuning on either product makes that product development data for future studies.
