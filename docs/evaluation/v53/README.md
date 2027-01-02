# Independent reading exposed a systematic false rejection

[Preregistered stress cases](PLAN.md) · [Joined results](summary.json) · [Preparation](../../../src/copperloop/secondread/variants.py) · [Native reader](../../../src/copperloop/secondread/native.py) · [Static reader](../../../src/copperloop/secondread/judge.py)

Two programs read the same submitted KiCad projects without the writer's channel recipe. Both repeated all 24 decisions with identical evidence under a fresh shuffled dispatch. **Only 12 of 24 cases have a correct decision supported by both readers.** This result suspends wider comparison.

| Expected outcome | Native inspection | Independent static program |
|---|---:|---:|
| Accept 12 equivalent edits | 12 accepted | 12 falsely rejected |
| Reject four electrical defects | 4 rejected | 4 rejected |
| Reject four assembly omissions | 4 rejected | 4 rejected |
| Reject four original bias changes | 4 rejected | 4 rejected |

The native process accepted synchronized symbol and footprint UUID changes, reordered instances and BOM rows, and same-width collinear track splitting on every work order. Each defective mate was identified at the intended gate. The static reader also reported each intended defect. It added a spurious schematic objection to the four electrical cases. Two readers agreeing on a rejection does not make every stated reason correct.

Every equivalent copy hit the static program's `unaccounted_symbol` check. Its power recognition depends on a library nickname beginning with `power:`. These projects add a local library whose ground symbol has a global power definition. The program treated that symbol as an unexplained ordinary component. The reader and evidence here stay frozen. A correction must independently verify the power definition, terminals and actual wiring and rerun the controls without dropping the original result.

## Evidence and limits

The programs were written separately. The static reader received the work order and file contract without the actual variants, project data or labels. The host varied dispatch order and stripped the recipe and case key from reader inputs. Each process got one source and one submission in read-only mounts. The native worker image and code mount are trusted infrastructure. This tests data flow and ordinary program behavior, with no claim of malicious-reader isolation or independent human adjudication.

The primary reader checks original objects, fixed added library assets, saved copper, ERC, DRC with refill and save, netlist, schematic parity, pad assignments, actual positions, lead coverage, BOM and population. Electrically admissible inputs proceed to endpoint calculations and ngspice. It shares native primitives and controlled library templates with the writer. Acceptance does not require regenerating the submitted board. The static program lacks native refill, complete physical checks and circuit simulation.

All 24 files come from four known engineering interventions across three public projects. They are paired mutations with known targets. Neither 24/24 in the primary reader nor rejection of all defect controls in the second establishes accuracy on other designs.

## Replay

```sh
uv run --frozen copperloop secondread check docs/evaluation/v53
for run in 1 2; do
  uv run --frozen copperloop secondread screen docs/evaluation/v53 --image "$NATIVE" --out "runs/read-$run"
done
uv run --frozen copperloop secondread compare docs/evaluation/v53 runs/read-1 runs/read-2
```

The first command checks recorded evidence, including the known failures. The native commands require the [development cache](../v47/README.md) and local KiCad 10 and ngspice image. Only the pinned corpus is accepted. A comparison that fails calibration exits 2. The archive contains no redistributable copies of the three source boards.
