# E14 · A transfer failure on two distant components

[中文说明](../../zh.md) · [Frozen plan](plan.json) · [Independent feasibility check](calibration.json) · [Trials](summary.json) · [Counts](statistics.json)

The bilateral rule passed **1/19** starts. Its predecessor passed **19/19**.
The guard that recovered 15 starts on the [four development boards](../bilateral/README.md)
rejected a useful joint move on a fifth board. Both policies made the same
first submission in every pair.

![Matched E14 submissions, enlarged around the collision between R1 and U1](report.png)

| Policy | Starts passed | First passes | Submissions | Placement failures | Graded boards |
|---|---:|---:|---:|---:|---:|
| Repeated fixed contact → try translation | 19 | 1 | 39 | 20 | 19 |
| Additionally require both movers to hit a fixed part | 1 | 1 | 73 | 72 | 1 |

## What transferred poorly

- R1 and R6 start about 35 mm apart. In the 18 fully blocked probes, the
  failed submissions all report **R1 overlapping U1**. R6 does not overlap
  a fixed component. The guard suppresses 52 candidate translations across
  the 18 failed runs. These are decisions inside the four attempts, with
  no additional board probes.
- On P01 the guarded solver moves R1 by offsets (8,7), (8,6), (8,5) and
  (8,4) in grid steps, colliding with U1 each time. The baseline instead
  moves both resistors upward by 0.75 mm on submission two. Its channel
  lengths are 18.905 and 25.971270 mm. The board passes with zero DRC
  errors and zero opens. P04 and P06 diverge on submission three. The
  other 16 losses diverge on submission two.
- P13 is the only first-pass success. Across **112 trials** there are seven
  distinct proposals, of which two pass. Eighteen baseline starts converge
  on the same successful proposal. The 19 starts are different probe
  conditions on one PCB. They are not independent boards.
- The observation supports testing a fallback for repeated one-sided
  failures. This run keeps the original decisions, including every failure.
  Any new policy designed with these outcomes will treat E14 as development data.

## What was fixed before evaluating

The [protocol commit](https://github.com/Gainlos/copperloop/commit/cc6263c0087c5775d14689cb05c96558c084f647)
precedes the recorded comparison. The archived plan contains the public
observation and source fingerprints. Both arms use the same policy files as
[v0.7.17](https://github.com/Gainlos/copperloop/commit/87d561e9ec3fe7d6cc6d58eb40e8894c105efe95).
Every run starts with a fresh copy of the same input and **one six-pair
placement probe**, then at most **four** submissions, including failures.
No model requests, hints from the feasibility solution or extra lookahead
were used. The 19-start schedule and independent grader are unchanged.

The [MIT-licensed thermostat PCB](https://github.com/The-BlackJack/vaillant-789-thermostat/tree/0a238078bbd2c32b7ad64ea541808fe56f7a8fc9)
was already used in placement experiments. It was held out of paired ECO
policy development. This comparison tests transfer across board geometry
and pin constraints.

## Work order and calibration

- Move R1 and R6 on a 0.25 mm grid. Keep orientation fixed. Clear a
  0.6 mm square at the positive-X, positive-Y corner of each original
  courtyard. Reconnect /PWM, /OPTO_A, /K7R and /K7 using 0.25 mm traces
  on F.Cu. The two named through-hole endpoints are A1.5 and J1.3.
  Two antenna rule areas lack a net name. Their geometry and rules stay
  protected and are excluded from editable plane selection.
- Some original tracks stop inside pads. The verifier requires connections
  between pad centres. For a consistent budget we summed the shortest
  unobstructed horizontal, vertical and 45° paths between the original pad
  centres for each channel. These are 17.208295 and 24.767494 mm. Round
  105% of the longer length and the original absolute difference **up** to
  0.25 mm. This gives 26.25 mm per channel and 7.75 mm maximum difference.
  The outside-window copper limit stays at 0.1 mm². These are geometric
  benchmark limits, without a claim about electrical performance.
- The [discarded fixtures](discarded.json) preserve two central-pad placement
  failures and one blocked route for the centred end fixture. Only the
  fixture locations changed in calibration. A separate corner-fixture
  submission scored 80.650 with a 7.246169 mm difference. It was independently
  regraded from the board and differs from every measured proposal.
- The report shows selected neighbouring courtyards within 4.2 mm of the
  original component boundaries. They are loaded for display only. The
  solver observes its two own courtyards and learns of collisions through
  the shared probe and its returned feedback.

## Reproduce

```sh
uv run copperloop eco report docs/eco/thermo/summary.json
uv run copperloop bench fetch
uv run copperloop eco replay docs/eco/thermo/summary.json
uv run copperloop eco thermo --jobs 4
uv run copperloop eco export --case E14
uv run copperloop eco grade --case E14 --board submission.kicad_pcb
uv run pytest -q tests/test_eco_thermo.py
```

Report regeneration is offline. Replay rechecks every probe and each distinct
proposal against the pinned source and KiCad. The integration test rebuilds
the calibration separately, including rejected setups, and checks that
removing a rule area fails integrity verification.
