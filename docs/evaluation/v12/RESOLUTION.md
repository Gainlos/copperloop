# Native transient resolution · prospective version 2

Version 1 is retained. Its full census disagreed with the reference model on **one of 115,920 samples**, while agreeing on all 1,512 design verdicts. Its calibration fails the original zero-disagreement gate. F04-1156 at nominal supply sag, 200 µs, has an inclusive 4.79 V lower bound. The first run measured 4.789999 V against the analytical prediction of 4.79000361049 V. Other measurements also failed, so the design remains rejected.

A one-design sensitivity check changed solver tolerances before varying the maximum step. The sweep uses ngspice 44.2, relative tolerance 1e-8, absolute current tolerance 1e-14 A and voltage tolerance 1e-11 V.

| Maximum step (µs) | 1 | 0.5 | 0.25 | 0.1 | 0.05 | 0.025 |
|---|---:|---:|---:|---:|---:|---:|
| VOUT at 200 µs (V) | 4.790004 | 4.790003 | 4.790003 | 4.790004 | 4.790004 | 4.790004 |

For version 2 use the first of the three finest agreeing settings, **0.1 µs**, with the stricter tolerances for **every** measurement on **all** catalogue substitutions. Rebuild every board. The workload, thresholds, zero-disagreement rule and absolute-error limits in [the original plan](ELECTRICAL.md) stay fixed. No deadband, rounding of thresholds or exemption for the observed case. Keep the first census independently auditable. This is a development-set correction after observing the data, with no transfer claim.
