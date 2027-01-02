# Geometry grader review, with labels assigned before execution

The [PCBA-Bench grader audit](https://arxiv.org/pdf/2612.43456) showed that regrading unchanged submissions can substantially alter conclusions. The earlier CopperLoop checks compared solvers with simulated behavior and tested a few assembly errors. Here the question is whether a legally equivalent drawing is accepted, and whether the verifier rejects forbidden copper even when the device values and logical nets are unchanged.

For each D01–D05 positive control, freeze 13 transformations before reading the new grades. Verify that the original design bytes match the locked control. Use the existing [participant rules](../../../src/copperloop/design/instruction.md). Assign the expected decision from those rules, independently of KiCad diagnostics.

| Expected | Variant | Reason |
|---|---|---|
| Pass | source | Positive control |
| Pass | renumber | Legal component references, unchanged connections |
| Pass | reverse | Opposite drawing direction and reversed path ordering |
| Pass | split | One continuous run described by two collinear segments |
| Pass | rear | One track on B.Cu between two plated pads |
| Pass | bend | Longer legal detour in an empty channel |
| Pass | parallel | Two distinct layers between the same plated pads, redundant but legal |
| Fail | gap | Supply track missing |
| Fail | swap | Change layers away from a plated pad |
| Fail | spur | A dead end extending from the input pin |
| Fail | duplicate | Identical segment, reversed direction |
| Fail | embedded | A shorter same-layer segment entirely on top of an existing run |
| Fail | retrace | Walk forward, backward, then forward again over part of the same copper |

These are five related synthetic control layouts, including two supply requirements, and 65 acceptance tests. They do not estimate agent performance or the rate of undetected errors in real boards. Run the original native grader first and keep all evidence. A supplemental audit may report a stricter check on the very same saved artifacts when a documented contract violation escapes. Keep original grades and digests, require unchanged passing witnesses and examine all other flips. No model use.
