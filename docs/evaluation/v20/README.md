# Functional development collection

[Admission plan](PLAN.md) · [Transport results](controls/summary.json) · [Paired records](controls/trials.json) · [Directory fingerprints](../../../src/copperloop/suite/transport.json) · [Direct control fingerprints](../../../src/copperloop/suite/controls.json)

Seven tracks expose **23 development variants**. The task ID includes the track, so two interfaces to the same requirement do not overwrite each other. Nine variants use four original KiCad example projects. Fourteen use four synthetic brief families. These are overlapping development exercises. They do not constitute 23 products, a test set or a model ranking.

| Source or brief | Related work orders | Scope |
|---|---|---|
| ADC, glitch, edges, sag | circuit F01–04, assembly F01–04, design D01–04 | Each electrical brief is reused first with fixed wiring, then purchasing, then open design. |
| Glitch and sag | firmware W01, design D05 | W01 inherits D02. D05 extends D04 with an early voltage limit. |
| StickHub | sense N01, N02 and receivers N01 | One project, two briefs. N01 is deliberately repeated. |
| ColdFire, PIC, video | receivers N03–05 and indicator L02, L01, L03 respectively | Two types of work on each project. L01 and L03 share a 5 V bench. |

The families track reuse. They are not mutually independent, and the synthetic briefs share a two-port template. For cross-project claims one would need new projects and separate development and test cohorts.

## What was checked

One local verifier image handled 46 Harbor 0.32.0 trials, using KiCad 10.0.8 and ngspice 44.2. Every unchanged task failed. Every private positive control passed. The job and trial locks, task digests, collected submission bytes, rewards and full grade payloads matched direct evidence, covering 4,133 electrical readings and 6,400 controller ticks in aggregate. Timing includes local orchestration. These are repeated checks on known designs. The positive control merely copies prepared files.

The pinned participant tree covers the instructions, environment definition and every starter file. The package lock also covers tests, verifier commands, network settings and task metadata. Private solutions are checked separately. The caller specifies the verifier image. A tag alone does not prove an image identity, so use an immutable digest for comparisons across machines. The direct grade digest excludes run-specific raw file hashes, while retaining the controller trace and any saved PCB digest in the grade. Offline checks cannot independently authenticate the original Harbor host or recreate native measurements.

## Use

```sh
uv run --frozen copperloop suite list
uv run --frozen copperloop suite list --json
uv run --frozen copperloop suite check docs/evaluation/v20/controls
```

To prepare a local study, use the matching [verifier image](../../../Dockerfile.kicad) with its original local KiCad examples. Build only the participant variant by default. Grant the participant access to the built environment and instructions, never the host directory. No KiCad project is distributed in the compact archive. Keep derived project copies local.

```sh
copperloop suite pack --track receivers --verifier-image copperloop:dev --out /reports/input
copperloop suite verify /reports/input --track receivers --verifier-image copperloop:dev
```

To reproduce the full control check, use an empty host output directory and a private build. Preload the two base images locally. Run Harbor from the host where the specified verifier image is available. Only the control check needs the private oracle. No network is available inside either task environment.

```sh
copperloop suite pack --verifier-image copperloop:dev --with-oracle --out /reports/control
copperloop suite verify /reports/control --verifier-image copperloop:dev --with-oracle
export HARBOR_TELEMETRY=0 DOCKER_DEFAULT_PLATFORM=linux/amd64
for arm in nop oracle
do
    uvx --offline --from harbor==0.32.0 harbor run -p /reports/control -a "$arm" -n 2 -o /reports/jobs
done
copperloop suite audit /reports/control /reports/jobs --verifier-image copperloop:dev --out /reports/audit
```

The comparison requires both complete plans and every expected trial. A missing job, changed task, runner exception or unscored trial invalidates the transport check. Retain incomplete jobs separately. A new run has its own timings and package hashes. The independent transport and grade checks determine whether it reproduces the control results.
