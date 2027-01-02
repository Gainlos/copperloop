# What was checked on the actual file?

This is an instrument calibration inspired by [PCBA-Bench Appendix C](https://arxiv.org/pdf/2612.43456). The [ECO preflight study](../../eco/preflight/README.md) already measures queries about *starting* geometry. This experiment records an electrical check of the participant's own saved candidate. All four public projects are development data. The earlier nominal and robust results are known.

Freeze the receiver package, script sources, controller and actor order before starting. Use the [repeated experiment protocol](../v24/PLAN.md) unchanged, with three repeats per board, concurrency one and three deterministic participants. Each starts by writing the same first nominal fit. One fresh process reads the written file, actual public PCB and requirements. Its analytical voltage and current calculations are predictions. The participant cannot see the separate private native verifier.

1. **Typical** measures all scenarios at nominal values only. It releases that design.
2. **Observe** measures nominal plus every independent tolerance corner. It releases that design even after a failed self-check.
3. **Respond** makes the same full check. Only if it fails, run the public worst-margin search once, write the result and check the saved replacement again. Release the last file even on a second failure.

The host records the ordered process outputs, fingerprints and stage durations before the separate verifier runs. Match *the last checked artifact* and the final delivered bytes. Join each recorded measurement by scenario, time, signal and component signs to its independent ngspice result. Report untested conditions, detected and missed failed probes, disagreement and repeatability. Missing, stale or incomplete evidence cannot count as a self-check. Also track revisions and how many recovered. Test for fabricated readings, stale evidence, omitted actions and misordered conditions. Retain all first designs. If their bytes match a verified control on this same board, compare the old and new weakest requirements.

The expected difference is confined to ColdFire. A successful observation may leave a failing file intact. The third arm changes the repair policy as well as the search after a warning. This design cannot measure spontaneous checking, attribute a learning effect to a model or establish performance on new boards. No paid model calls.
