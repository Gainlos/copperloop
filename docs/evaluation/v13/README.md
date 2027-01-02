# A real project, two receiver briefs and independent execution

**The 147 native checks represent one project.** Both work orders use the passive network at U1.41 on Stefan Hamminga's StickHub. This is a public development study. The new loads and specifications describe a hypothetical test bench. No conclusion about the original hub, controller ratings or whole-product performance follows from a failed control.

[Source admission](ADMISSION.md) · [Sampling rule](VALIDATION.md) · [Physical sample summary](validation/summary.json) · [Measurements](validation/measurements.jsonl) · [Harbor checks](harbor-check.json)

## From source to admissible measurements

The prior [v12 source audit](../v12/README.md) checked eligibility for signal repair. Its original zero yield stands. Here the independent criterion is a pair of real schematic and PCB files containing extractable passive networks.

| Source | Boards considered | Zero DRC errors and opens | Exact-match candidates | Candidates with pin-verified aliases |
|---|---:|---:|---:|---:|
| [KiCad 10.0.8 demos](paired-stock.json) | 19 | 7 | 1 | [4](stock-pins.json) |
| [Source demos](paired-source.json) | 20 | 8 | 1 | [2](source-pins.json) |

The exact match identified the same StickHub content in both sources. Three more distributed projects passed the later [escaped-slash diagnostic](ALIASES.md). This post-hoc diagnostic applies only when names have a unique mapping and every terminal matches. A remaining schematic-parity warning still excludes a board. Extra candidates are discovery leads. Their local library and ERC warnings remain visible. Do not combine source revisions as independent projects.

The native grade starts from a byte-pinned project including its local libraries, schematic, PCB and rules. The participant submits a reference-to-value JSON map. Only substitutions on the chosen sense node can reach the editor. It changes both files, marks changed manufacturer identifiers as synthetic and clears stale prices where present. This is an evaluation copy with no procurement validity. KiCad 10.0.8 re-exports XML connectivity and saves a refilled board. The verifier compares the entire saved PCB to the same platform's native unchanged control after masking only permitted metadata. All other elements remain protected. It checks the exact four-terminal boundary, values and footprints before creating the private ngspice deck from the confirmed parts. The 100 nF original uses the equivalent 0.1uF field spelling.

## Evidence

| Brief | Catalogue | Analytical nominal | Analytical with corners | Native sample | Native nominal | Native with corners |
|---|---:|---:|---:|---:|---:|---:|
| N01, 3.3 V receiver | 3,584 | 33 | 21 | 84 | 33 | 21 |
| N02, lower voltage and tighter current | 3,584 | 12 | 8 | 63 | 12 | 8 |

All predicted nominal positives were sampled. The remainder includes boundary negatives, deterministically sampled negatives and controls. **16 of the 45 nominal passes failed tolerance checks.** Across 7,938 measured values, the independent time-response equations and ngspice agreed on each gate with zero errors beyond the predefined absolute limits. No record was missing or interrupted. Only the sampled designs were run through native tools. The enriched samples cannot estimate the population success rate.

Unchanged and DC-only selections failed both briefs. The nominal, robust and alternate designs passed both when selected for their own brief. Reusing each robust design unchanged on the opposite brief failed twice. Identical selections on one brief share a single verification record. These are deterministic controls.

## Reproduction

Use the [pinned offline verifier](../v12/README.md#work-locally). The image supplies the original KiCad demo tree at /usr/share/kicad/demos. Specify another identical source with `--demos`. Keep each original README and license locally with its project, including StickHub's own LICENSE.md. This repository contains measurements and file digests. Do not include project copies or private task bundles in publications.

```sh
copperloop eval networks /usr/share/kicad/demos \
  --inventory docs/evaluation/v12/source-audit/stock-demos.json --out /tmp/pairs.json
copperloop eval networks /usr/share/kicad/demos --match-by-pins \
  --inventory docs/evaluation/v12/source-audit/stock-demos.json --out /tmp/pairs-pins.json
copperloop sense export N01 --out /tmp/job
copperloop sense grade N01 /tmp/job/changes.json --out /tmp/unchanged
copperloop sense validate --workers 2 --out /tmp/physical
copperloop sense audit /tmp/physical --out /tmp/checked
```

The unchanged grade returns 1. A missing native dependency or wrong project identity is an infrastructure failure. Offline checking of the compact measurements requires neither KiCad nor the original project.

```sh
uv run --frozen copperloop sense check docs/evaluation/v13/validation
```

## Harbor transport control

Harbor 0.32.0 ran ten separate-environment tasks with both the no-op and oracle controls. Four standalone PCBs, four assembly variants of the same coupons and two briefs on one real board make ten configurations. All ten no-ops scored 0 and all ten known-good controls scored 1. The participant sees an ordinary Python environment containing only public work files. A separate verifier receives the declared output files. Both runtime networks are disabled. Only explicit private smoke bundles include an oracle directory. No model was used.

The comparison checked identical task checksums for both arms, separate verifier status, submitted input hashes, grades, individual gates and all **876** numeric observations against the direct runs. A missing trial, duplicate trial, infrastructure exception or changed measurement fails the comparison. This tests transport and grader consistency. It provides no evidence of LLM performance.

```sh
uv run --frozen copperloop harbor assembly F04 --with-oracle --out runs/harbor-smoke/assembly-f04
export HARBOR_TELEMETRY=0 DOCKER_DEFAULT_PLATFORM=linux/amd64
uvx --from harbor==0.32.0 harbor run -p runs/harbor-smoke/assembly-f04 -a nop -o runs/smoke-jobs
uvx --from harbor==0.32.0 harbor run -p runs/harbor-smoke/assembly-f04 -a oracle -o runs/smoke-jobs
```

Build the image tagged `copperloop:development` first or specify a local `--verifier-image`. For the full matrix, generate all ten private bundles in a fresh directory, then use that directory as the Harbor path for both controls. The sense exporter needs the pinned demo tree. Compare the full job folder with matching direct control folders using the script below.

```sh
uv run --frozen python ci/check_functional_harbor.py runs/matrix-jobs \
  --circuit runs/circuit-controls --assembly runs/delivery-controls \
  --sense runs/physical --out runs/transport-check.json
```
