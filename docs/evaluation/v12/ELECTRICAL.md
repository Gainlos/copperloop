# Passive electrical development pilot · preflight protocol

## What changes

The initial artifact is an original, fully routed KiCad coupon. All four work orders target behavior beyond static DRC. Keep geometry and connectivity fixed. Expose the starting PCB, component catalogue and all stimuli and measurement windows to every policy. Only replace the designated Value tokens in the submitted PCB. Keep project sidecars, formulas, solutions and simulator inputs outside the agent workspace.

| Work order | Public requirement | Catalogue | Tolerance cases including nominal | Checks per submission |
|---|---|---:|---:|---:|
| F01 | ADC voltage and supply current at two loads | 72 | 5 | 20 |
| F02 | Glitch rejection and enable delay | 72 | 5 | 20 |
| F03 | Positive and negative edge sensitivity and recovery at two loads | 72 | 5 | 40 |
| F04 | Sensor supply sag, load burst and recovery | 1,296 | 17 | 85 |

The catalogue and thresholds in `functional/spec.py` are fixed for the native census. Each resistance is ±1% and each capacitance ±10%. Check the nominal value and every independent combination of tolerance endpoints. Scenarios are ideal lumped networks. Only sampled limits are measured. No guarantee for all interior tolerances, all times, signal integrity, EMI or fabricated devices.

## Prospective acceptance for the full native census

A first analytical scan and one native run of each starting state informed this development plan. These coupons are calibration data. There are four exercises on two physical layout patterns, no hidden projects. Count each combination as a verifier cross-check only.

1. Generate each allowed substitution, then run KiCad 10.0.8 in a fresh directory with zone refill, save and machine-readable DRC. Reject invalid input or unauthorized content before invoking a native tool. A passing submission needs no errors or opens and no unauthorized changes. Preserve warnings. Re-extract all terminal nets and values after saving.
2. Build only trusted simulator statements from re-extracted catalogue values and checked nets. Run ngspice 44.2 with startup files disabled. Missing, duplicate, malformed or non-finite probes, a native tool fault or timeout yield no electrical verdict. Keep infrastructure failures separate from physical and electrical rejections.
3. Grade inclusive measurement windows conjunctively. Record every observed value, limit, stimulus, corner and signed normalized margin. Report nominal-only false accepts as a separate ablation. Never grade on agreement with a witness's part choices.
4. Compare to closed-form DC and time responses with independent implementations. Flag **any** pass disagreement and any point error over 0.0005 V or 0.0000005 A. Preserve exceptions, including near-zero and exact-boundary cases. An incomplete census cannot pass. Keep tolerances fixed when investigating failures.
5. Run deterministic weak and strong policies under identical public information and a single final submission. Reserve a separate Agent arm under the same rules. No paid calls in this run. Neither the exhaustive audit nor a scripted control is an Agent result.
