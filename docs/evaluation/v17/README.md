# Does a supply supervisor actually need a more complex circuit?

[Predeclared brief](PLAN.md) · [Three-part extension](EXTENSION.md) · [Control results](controls/summary.json) · [Graph census](census.json) · [Transport comparison](harbor-check.json)

The [D04](../v16/README.md) two-part answer remains valid. D05 adds three public conditions for a different, hypothetical supervisor. At 20 µs into the supply sag, OUT must still reach 4.975 V. A simultaneous sag and load burst must keep OUT within 4.75–5 V at 40 sample times. A separate 1 Ω load must draw at most 20 mA. The original checks, catalogue, routing rules and cost ceiling remain in force.

## What makes the new brief harder?

Enumerate undirected multigraphs over the specified nets, removing internal-node aliases and pin-order duplicates. Require a non-ground signal path, a DC reference for every internal node and two terminals per used net. Enumerate stock choices without counting permutations of identical parallel branches. Each result below is a catalogue circuit under the ideal RC model. These are not independent tasks or physical runs.

| Parts | Graphs | Stock-eligible circuits | Pass D04 | Pass D05 | D05 without early limit | Without simultaneous test | Without current limit |
|---:|---:|---:|---:|---:|---:|---:|---:|
| 1 | 2 | 32 | 0 | 0 | 0 | 0 | 0 |
| 2 | 14 | 3,375 | 2 | 0 | 2 | 0 | 0 |
| 3 | 99 | 350,757 | 169 | 0 | 161 | 0 | 0 |

Across all 354,164 eligible circuits, **the early voltage threshold removes all small solutions**. With the early limit removed, the current condition eliminates eight of the prior three-part solutions. The simultaneous-load check alone eliminates none of them. It has physical meaning in the specification, but no observed incremental discrimination on this subset. No exhaustive claim is made for larger circuits. The first exploratory enumeration incorrectly paired sorted references and mixed-family labels. Its results were discarded. The corrected generator binds each value to its original reference and validates the component family. Automated checks include mixed-order and parallel parts, a full fresh census and a comparison against the archived counts.

## Independent verification

A joint two-stage design using two 220 Ω resistors and two 4.7 µF capacitors passed. A five-part alternative adding 2.2 µF at the intermediate node also passed. The two designs used 14 and 19 synthetic cents per unit, respectively. The nearest three-part circuit, 330 Ω with two 4.7 µF capacitors, reached 4.973053 V at its worst early corner and missed only that gate. The D04 primary and alternate both failed the early test. This isolates the cause without retroactively grading old solutions against new requirements.

The physical run covered one blank, two simple baselines, two passing designs, two previous solutions and three routed nearest misses. In total, 4,183 samples were rechecked against an independent linear RC model with zero threshold disagreements. For both passing designs an extra ngspice minimum search at 0.05 µs maximum step and a separate 0.1 µs analytical sweep covered the combined pulse window and 50 total tolerance cases. The largest gap between a public minimum and the fine-step minimum was 8 µV. No sampled pass concealed a failed minimum in this diagnostic. These tests use ideal parts and finite time windows. The static 1 Ω case is a modeled load, with no thermal or short-circuit safety certification.

## Reproduce

```sh
copperloop design export D05 --out /tmp/d05
copperloop design grade D05 /tmp/d05/design.json --out /tmp/d05-grade
copperloop design controls --suite stress --workers 2 --out /tmp/d05-study
copperloop design audit --suite stress /tmp/d05-study --out /tmp/d05-archive
copperloop design check --suite stress docs/evaluation/v17/controls
copperloop design census --out /tmp/census.json
copperloop harbor design D05 --out /tmp/harbor-design-d05
```

Choose new output names. Only actual grading and control execution require KiCad 10.0.8 and ngspice 44.2. The blank starter fails by design. The last two checks before export use no native programs. The [separate Harbor verifier](../v16/README.md) matched the two direct control grades and all 799 measured samples in the passing trial. Compare this pair with `python ci/check_functional_harbor.py JOBS --stress /tmp/d05-study --out RESULTS.json`. No model or blind project was involved.
