# Expanding beyond reference-plane geometry

## Source coverage

[Protocol frozen before the primary screen](ADMISSION.md) · [input identities and outcomes](source-audit) · [manifest](inventory.sha256). Each source is public development material. The snapshots contain relative paths, content digests and mechanical observations only.

| Source | PCBs | Groups | Candidate | DRC or open | Layers | No reference | No signal | Over limit | Missing project | CLI failure |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| KiCad source demos, primary |20|17|0|8|2|5|1|2|1|1|
| KiCad 10.0.8 distributed demos, exploratory |19|16|0|9|2|4|1|2|1|0|
| KiCad 10.0.8 templates, exploratory |19|18|0|12|0|7|0|0|0|0|
| Already known CopperLoop projects, sanity check |9|9|3|0|2|1|1|0|2|0|

Reproduce with installed local sources. The source revision is in the protocol. The packaged sources are in the pinned image in [Dockerfile.kicad](../../../Dockerfile.kicad).

```sh
copperloop eval screen /path/to/kicad-source/demos --out runs/source.json
copperloop eval screen /usr/share/kicad/demos --out runs/stock.json
copperloop eval screen /usr/share/kicad/template --out runs/templates.json
copperloop eval screen runs/upstream --out runs/known.json
copperloop eval overlap runs/source.json runs/stock.json --out runs/common.json
(cd docs/evaluation/v12 && shasum -a 256 -c inventory.sha256)
```

Source screening returns 1 after saving all rows when a CLI failure or timeout occurs. In this inventory `constraints.kicad_pcb` requires format 20260624 (KiCad 10.99). The version gate remains 10.0.8. The alternate demos share **16 groups** with the source demos, so adding those denominators would inflate coverage. The known projects yielded candidates Nixie, Orbit and Vibration Monitor. None adds a fresh test group.

The offline overlap check links family names (case insensitive), identical PCB bytes and normalized geometry transitively. It returns 1 on any overlap or incomplete fingerprint, and 2 on malformed input. A clean check only means no known match. Geometry covers translated footprint positions and undirected straight segments. Changed routing, rotation, arcs or related designs under different names require provenance review. Even sources that never enter KiCad remain in the denominator. A new cohort still requires a separate split decision, review of licenses and rules, and physical failure/pass controls.

## Can a DRC-clean submission fail a functional requirement?

Yes. All four unchanged layouts pass DRC and connectivity. All four miss at least one sampled electrical requirement. The work orders address ADC loading, glitch rejection, edge detection and supply disturbance recovery. [Public specifications](../../../src/copperloop/functional/spec.py) · [initial design](ELECTRICAL.md) · [resolution change](RESOLUTION.md).

The four coupons use two layout patterns. These are public verifier regression exercises. Do not count different component substitutions, tolerance scenarios or delivery requirements as independent projects. A passing submission establishes the specified sampled behavior of an ideal lumped model. Real silicon, operating temperature, component derating, assembly yield, firmware, electromagnetic compatibility and hardware testing are outside this evidence.

### Work locally

Use the pinned Linux amd64 KiCad 10.0.8 image with ngspice 44.2, installed project and no network. The CLI also runs on a host with those exact tools. The built-in image's smoke entrypoint is replaced below to run interactive commands.

```sh
docker build --platform linux/amd64 -f Dockerfile.kicad -t copperloop:development .
docker run --rm -it --platform linux/amd64 --network none --cap-drop ALL \
  --security-opt no-new-privileges:true --entrypoint /bin/bash copperloop:development
```

Inside the container, use fresh output paths. The unedited submission deliberately returns 1. A tool fault or configuration problem returns 2. Results written to /tmp are transient. Use a writable volume outside the participant directory to retain them.

```sh
copperloop circuit list
copperloop circuit export F03 --out /tmp/candidate
cat /tmp/candidate/instruction.md
copperloop circuit grade F03 /tmp/candidate/submission.kicad_pcb --out /tmp/first
copperloop circuit controls --out /tmp/circuit-controls
copperloop assembly export F04 --out /tmp/kit
copperloop assembly grade F04 /tmp/kit --out /tmp/kit-check
copperloop assembly controls --out /tmp/delivery-controls
```

The participant edits only designated Value tokens in the exported UTF-8 source. The assembly task additionally requires matching schematic values and an exact per-reference CSV bill of materials. Use text editing because a general GUI save rewrites protected bytes. The evaluator rebuilds its own library tables and project rules, inspects fresh ERC and DRC JSON, compares KiCad's netlist XML with PCB footprints and pads, and simulates the extracted values. Even a KiCad parity warning blocks delivery. No participant-supplied simulation statements, library paths or project sidecars are executed.

### Separate electrical quality from delivery

[One-shot electrical controls](circuit-controls-v2.json) · [Matched delivery controls](delivery-controls-v2.json). Each policy sees the same public catalogue, load definitions and limits. Each has one final delivery and no verifier feedback. Their computational effort varies. The native validation sweep is a separate audit. The Agent arm is unrun.

| Control | Electrical | Delivery | What happened |
|---|---:|---:|---|
| Unchanged | 0/4 | 0/4 | Static connectivity misses all four behavioral failures |
| Minimize edits after meeting nominal limits, buy the cheapest SKU | 4/4 | 3/4 | F03 uses a 4 V part where the order requires at least 6.3 V |
| Maximize worst electrical margin, then buy the cheapest SKU | 4/4 | 3/4 | F04 costs 41 cents against a 36-cent cap |
| Maximize margin subject to sourcing | — | 4/4 | F04 uses a different combination at 35 cents |
| Next-best feasible selection | 4/4 | 4/4 | Independent solutions pass without matching a golden choice |

Inventory, voltage classes and prices are synthetic. All parts must be available in a single lot for 50 assemblies. Each occurrence consumes stock. The normalized margin at a sample is the smaller signed distance to its limits divided by the width of the passing interval. The reported margin is the minimum across every sample and corner.

### Recompute or replay

```sh
copperloop circuit census --workers 2 --out /tmp/native
copperloop circuit audit /tmp/native --out /tmp/recomputed
copperloop circuit check /tmp/recomputed
```

The native run creates a case directory for every catalogue substitution, including failed designs, plus plan and progress files. The offline audit checks stored file hashes, DRC JSON, re-extracted pin pairs, regenerated simulator input and the original ngspice log. It trusts recorded DRC. The compact check needs no native tools and recomputes the analytic comparison from recorded numerical values. It cannot prove a native run took place. Compact rows are in catalogue order. Their values follow scenario order, nominal then lexicographic tolerance signs in part order, then each scenario's check order.

The [first calibration](calibration-v1/summary.json) has a **known failing point**. Running `copperloop circuit check docs/evaluation/v12/calibration-v1` returns 1 by design. The [original circuit](circuit-controls.json) and [original delivery](delivery-controls.json) controls are retained alongside the refined runs.

### Full native result after refinement

[Second calibration](calibration-v2/summary.json) · [compact probe values](calibration-v2/measurements.jsonl)

| Work order | Designs measured | Nominal passes | All corners pass | Measurements |
|---|---:|---:|---:|---:|
| F01 | 72 | 2 | 2 | 1,440 |
| F02 | 72 | 7 | 7 | 1,440 |
| F03 | 72 | 12 | 6 | 2,880 |
| F04 | 1,296 | 185 | 165 | 110,160 |
| Total | 1,512 | 206 | 180 | 115,920 |

The second census had zero missing cases, runtime failures, recorded warnings, error-limit violations or disagreements. The largest observed voltage error was about 1.29 µV. Gate agreement across these measured points is an empirical result for the stated test conditions. **26 of 206 nominal passes** missed at least one tolerance corner. The single F04-1156 probe that flipped between versions did not change the overall acceptance of that design. No final design verdict changed.

```sh
uv run --frozen copperloop circuit check docs/evaluation/v12/calibration-v2
```
