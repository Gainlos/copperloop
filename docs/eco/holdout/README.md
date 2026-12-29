# What transferred to a fourth board?

[中文说明](../../zh.md) · [Prior three boards](../coupling/README.md) · [Evidence](summary.json) · [Statistics](statistics.json)

**Neither solver passed any of 19 starts on MIDI4MiSTer.** Both algorithms had
the same six-site probe and four submissions per start. They differed after
the first action in eight cases, yet failed placement on all 152 submissions.
An independently constructed legal board passes the same grader.

![E13 failure matrix and overlapping components](report.png)

## Board and work order

The [pinned MIT-licensed project](https://github.com/KabukiFlux/MIDI4MiSTer/tree/ec68313e4b5a2be382f41cdfd56340fd08b3e9e6)
was used previously for copper work. This is its first paired ECO experiment.
The [order](../../../src/copperloop/eco/paired/midi.py) covers two neighbouring
MIDI outputs. Move R6 and R7 for a test fixture and reroute four front-layer nets
to the original vias and plated J4.2 and J4.3 connector terminals. All vias,
rear copper, locked runs, component orientations and unrelated objects must
survive. Only these named header terminals are authorised on the new task.
The ordinary routing cases still require front SMD endpoints.

The original copper lengths were 18.419168 and 14.498843 mm. Each channel may use
up to 19.5 mm, derived by rounding 105% of the longer length up to the next 0.25 mm.
The 4 mm difference limit rounds the existing 3.920325 mm up to the next 0.25 mm.
These are geometric regression limits for this task, not MIDI electrical specifications.
The 0.1 mm² outside-window limit and existing paired grader remain in force.

## What the zero means

- The controller receives the two movable courtyards, endpoints, fixed lengths and
  fixture geometry. Neighbouring static objects are revealed by the one probe
  and subsequent failures. All 19 probes returned six conflicting positions.
- The v0.7.9 margin control and v0.7.14 joint policy were frozen before these
  trials. Both favoured estimated length balance. All 76 submissions from
  the joint policy hit both R8 and U1 with R7. In 68 of those, R6 also hit J4.
- The [separate feasibility check](calibration.json) moved both parts 0.5 mm
  toward the header. KiCad reported no opens or errors, a 3.955472 mm
  difference and a score of 87.659. This board was verified before the
  comparison and is absent from the policy inputs and statistics.
- The 38 solver runs attempted 16 distinct proposals. This is one held-out board
  with 19 starting probes. The result is evidence of a specific transfer failure,
  not an estimate across all MIDI designs. Follow-up work on E13 is development
  on a seen board.

## Reproduce

```sh
uv run copperloop eco report docs/eco/holdout/summary.json
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/holdout/summary.json
uv run copperloop eco holdout --jobs 4
uv run copperloop eco export --case E13
uv run copperloop eco grade --case E13 --board submission.kicad_pcb
```

Report rendering is offline. Fetch retrieves the pinned input files if absent.
Replay checks the observations, placement outcomes and distinct proposals via the
original local engine. The CLI also accepts E13 in the interactive practice mode.
The integration test independently rebuilds the calibration board with KiCad.
