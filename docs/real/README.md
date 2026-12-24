# Copper edits on three public KiCad boards

**13 tasks, 30 permitted edits and 13 unchanged-board checks.** Six tasks modify
existing planes, six add local pours and one tests whether the verifier catches
a disconnection. The board designs come from GitHub. CopperLoop supplies the edit
requests, rectangles, thresholds and injected fault.

[中文说明](../zh.md) · [Pinned inputs](../../src/copperloop/real/sources.json) · [Task definitions](../../src/copperloop/real/cases.json) · [All KiCad measurements](verification.json) · [Verifier](../../src/copperloop/real/grading.py)

## Try the repair

Install Python 3.11+, uv and KiCad CLI 10.x. From the repository root, run

```sh
uv sync --locked
uv run copperloop bench list --suite real
uv run copperloop bench fetch
uv run copperloop bench run --suite real --strategy fixed --case rz-10 --case rz-11
```

Open the printed `index.html` link and select a case. Compare the input, each trial,
the acceptance checks and the tool trace. Orange dashed outlines mark the requested
windows. On a two-sided plane, expand **Compare B.Cu** to inspect the second side.

- **rz-11** removes ground copper in an 8 × 5 mm window on In1.Cu of the STM32 board.
  The requested window is empty, but KiCad reports one unconnected item. The change
  also extends 0.002239 mm² beyond the edge tolerance. The board gets **0/100**.
- **rz-10** starts with that same cutout in a separate copy. It requires a new pour
  inside the window, contact with a specific ground via, restored connectivity and
  at least 99.5% fill. The fixed planner first gets **98.78%** with a 0.75 mm
  clearance. It retries with 0.508 mm and reaches **99.72%** with zero unconnected
  items. DeepSeek selected 0.508 mm on its first graded attempt.

## Inputs and provenance

| Project and pinned board | Upstream license | What the runner uses |
| --- | --- | --- |
| [STM32F4 reference PCB, REV2](https://github.com/pms67/STM32F4-Reference-PCB/blob/e0d1d8de53d43a6b82d834afdee54867cc44e89b/STM32F4_REV2.kicad_pcb) | [MIT · Philip Salmony, 2020](https://github.com/pms67/STM32F4-Reference-PCB/blob/e0d1d8de53d43a6b82d834afdee54867cc44e89b/LICENSE) | Standalone board with KiCad defaults. The legacy `.pro` is omitted. |
| [MIDI4MiSTer](https://github.com/KabukiFlux/MIDI4MiSTer/blob/ec68313e4b5a2be382f41cdfd56340fd08b3e9e6/kicad/MIDI_4_MiSTer.kicad_pcb) | [MIT · Kabuki Flux, 2025](https://github.com/KabukiFlux/MIDI4MiSTer/blob/ec68313e4b5a2be382f41cdfd56340fd08b3e9e6/LICENSE) | Board and matching `.kicad_pro`. A single `/GND` zone spans both sides. |
| [Caldera keyboard, left half](https://github.com/christianselig/caldera-keyboard/blob/2676d8d55ad5af841f4b7cc96bdcaa75f8723952/ergogen/output/pcbs/left_finished.kicad_pcb) | [MIT · Christian Selig, 2024](https://github.com/christianselig/caldera-keyboard/blob/2676d8d55ad5af841f4b7cc96bdcaa75f8723952/LICENSE) | `left_finished.kicad_pcb` with a copy of `left.kicad_pro` named to match the working board. |

Only `bench fetch` downloads inputs. It checks each file against its pinned SHA-256
and stores the board, available project settings and upstream license under
`runs/upstream/<project>/<commit>/`. Use the same `--cache DIR` on fetch, verify
and run to relocate this cache. Every use rechecks the bytes. For a checksum
mismatch, fetch into a clean directory. No upstream scripts are executed.

Upstream files stay out of this repository. Each trial directory contains
`UPSTREAM-LICENSE`. Third-party footprints and models retain their own terms.
No external footprint libraries, 3D models, custom rule files or schematics are
fetched. Test outputs need independent engineering review before fabrication.

## Task map

| Cases | Board | Acceptance goal |
| --- | --- | --- |
| rz-01, rz-02 | STM32 | Change only the GND or +3V3 inner-plane clearance. Keep at least 80% fill. |
| rz-03, rz-12 | MIDI | Change the shared plane clearance. Reach 64% on both layers, or 60% with a 0.30 mm gap to the MIDI input via. |
| rz-04, rz-05 | STM32, MIDI | Cut an interior window in the existing power plane or the two-sided ground plane. |
| rz-06, rz-07 | STM32 | Pour local ground copper on the front or back. Cover the designated via and reach 65% or 98% fill. |
| rz-08, rz-09, rz-13 | Caldera | Pour in a 10 × 12 mm window. Reach 50% on front, 55% on back, or 45% on front with a 0.30 mm gap to the RST via. |
| rz-10, rz-11 | STM32 | Repair a deliberately disconnected ground plane and test the damaging cutout separately. |

**Why measure the via gap?** In rz-13 the 0.20 mm option fills 53.84% of the
window and passes KiCad DRC, yet leaves only 0.2005 mm to the RST via. The 0.40 mm
option fills 48.26% and leaves 0.4005 mm. Only the latter meets both requirements.
The extra gap is a benchmark objective. Distance is measured from the saved fill
to the outside of the round through via, taking the minimum across affected layers.

## Reproduce the runs

```sh
uv run copperloop bench verify --suite real
uv run copperloop bench run --suite real --strategy fixed
uv run copperloop bench run --suite real --strategy smallest
uv run copperloop bench run --suite real --strategy feedback --dsh
```

The first three commands work offline after fetching the inputs. The last uses
the DeepSeek API and can incur charges. Omit `--dsh` to use `DEEPSEEK_API_KEY`.
Use `--case rz-13` for a single case, or repeat the flag. `--strategy single`
limits a live run to one graded edit. The synthetic `density` strategy needs a
layer choice and is unavailable here.

The MCP tools expose the task, allowed edits, via coordinates, zone identities,
bounds, layer and net names, counts and measured feedback. The host keeps the
reference labels, original files and verifier separate. Every permitted benchmark
edit is pre-approved for a new working copy only. There is no arbitrary path or
general board editor in the model's tools.

### Observed runs with KiCad 10.0.8

| Strategy | First pass | Recovered after miss | Solved | Graded edits¹ | Control rejected |
| --- | ---: | ---: | ---: | ---: | ---: |
| [Fixed order](fixed.json) | 2/12 | 10/10 | 12/12 | 26 | 1/1 |
| [Smallest clearance first](smallest.json) | 10/12 | 2/2 | 12/12 | 14 | 1/1 |
| [DeepSeek Flash + feedback](feedback.json) | 8/12 | 4/4 | 12/12 | 16 | 1/1 |

¹ Counts cover the 12 solvable tasks. Each strategy made one additional edit on
the control. All three finished with 100 mean points on solvable tasks and no
execution errors. The live record combines two disjoint batches (rz-01–11 and
rz-12–13), one run per case, 63 requests, 91,700 input tokens and 14,237 output
tokens including the control. First-pass counts come from those same runs.

Plans are tightly bounded. A case has one to three permitted clearances, with
enough budget to try each once. Fixed order tries larger clearances first.
Smallest-first is a strong baseline and made fewer edits than the model.
All strategies could exhaust the search space. These single runs measure tool use,
constraint handling and regression behavior on three layouts. They cannot establish
a general model ranking or isolate a causal benefit of feedback.

## How the verifier rejects false positives

1. KiCad normalizes and refills a fresh board twice to stabilize legacy layer aliases.
   The original must have zero non-excluded DRC errors and zero unconnected items.
   Only rz-10 then receives a deliberate one-connection fault. Warnings stay visible.
2. Every trial starts from the same case input. The verifier checks all non-zone
   objects, the target UUID, unchanged zone definitions, other fills and generated
   teardrops. KiCad can renumber generated teardrop priorities on save.
3. For an existing plane, the lowest actual filled fraction across its layers
   determines coverage. A cutout requires previously occupied copper and at most
   0.001 mm² residual per layer. The displayed 100% for a cutout is a binary
   empty-window check. The total change beyond a half-minimum-width edge band
   must stay within 0.001 mm².
4. A local pour must match the rectangle, net and layer, reach its ground via and
   stay in the window within 0.001 mm². An adjacent same-net fill on that layer
   may be trimmed within 0.25 mm of the window. New disconnections, changed
   routing, an undersized via gap or any failed physical check yield zero.
5. A physically valid board earns up to 50 points for progress and 50 for reaching
   the target. Comparisons use unrounded measurements. Only the last graded board
   counts. Errors get zero. The negative control is excluded from completion and
   mean score. It must exhibit the expected disconnection and excess copper change
   to count as exhausted.

`verify` checks the unchanged board and every allowed edit independently. It exits
nonzero on label drift. The [offline evidence tests](../../tests/test_real_evidence.py)
reconstruct all three strategy summaries from the measurements even on CI machines
without KiCad. Re-run verification when changing KiCad versions.
