# Does the participant act on a failed self-check?

[Protocol](PLAN.md) · [Public program](../../../participants/selfcheck.py) · [Driver](../../../participants/reviewers.py) · [Paired data](controls/paired/summary.json) · [Process outputs](controls/steps.json) · [Attribution](controls/readback.json)

On ColdFire, a design passed all six nominal checks but failed **10 of 48 additional tolerance checks**. Checking the complete envelope caught all ten. Releasing the unchanged file still failed. A third program searched again after a warning, reread the new file and passed all 54 checks. The weakest voltage during the 200 µs contact pulse went from 0.500283 V to 0.473594 V against a 0.48 V upper limit.

| Script | Checks on first saved candidates | Warnings by file | Revisions | Final passes | Median participant time |
|---|---:|---:|---:|---:|---:|
| Nominal values | 84 / 3,444 | 0 | 0 | 9 / 12 | 934 ms |
| All corners, unchanged | 3,444 / 3,444 | 3 | 0 | 9 / 12 | 931.5 ms |
| All corners, one possible revision | 3,444 / 3,444 | 3 | 3 | 12 / 12 | 1,132.5 ms |

All 36 Harbor trials ran with one final file, a separate native verifier and no retries. Each arm covered four known projects three times. StickHub, PIC and Video passed in all three arms. ColdFire accounted for the whole difference. Each repeat reproduced the same outcome and bytes. For each arm, pass@1, pass@3 and pass^3 were identical. Each metric was 75% in the first two arms and 100% in the revision arm. The [paired summary](controls/paired/summary.json) reports per-board numbers, failures, time and usage coverage. The 10,332 native readings had no analytical disagreements. There were no model calls, missing trials, runtime errors or budget stops.

![Pre-submission checks on the same two ColdFire designs](checks.png)

## How to read this result

The [PCBA-Bench log analysis](https://arxiv.org/pdf/2612.43456) in Appendix C motivated a narrower, machine-verifiable instrument. It checks the candidate file that existed at a particular step. A preflight check of the original board, solver prediction or final claim cannot establish that evidence.

Each host-side script first writes a nominal design. An isolated Python process rereads the file, PCB and public requirements. The host logs the ordered commands and returned data. The offline audit verifies phase order, artifact identity, policy fingerprints and all predicted values with an independent implementation. It then joins measurements by stimulus, signal, time and component tolerance signs. Every final comparison uses the actual archived grade for that trial. For revised drafts, the first reference is the byte-identical design delivered by the nominal program in the same repeat and project. No second native submission was available to the participant.

These are scripted decisions on known data. The repair script uses a stronger search after a warning. This experiment establishes instrument behavior, without measuring voluntary checks or a model effect. Offline reconstruction trusts archived host evidence and cannot authenticate a provider or physical measurement. Hashes identify files and repeated event contents. They do not prove the runner was trustworthy.

## Verify and repeat

```sh
uv run --frozen copperloop experiment check-readback docs/evaluation/v28/controls
```

To rerun the [isolated job protocol](../v24/README.md), prepare the four public receiver tasks and build the matching verifier first. Run from the repository root with a new output directory and locally cached dependencies.

```sh
root=$(mktemp -d)
uv run --frozen copperloop experiment plan /reports/receivers \
  --actors docs/evaluation/v28/actors.json --verifier-image copperloop:dev \
  --repeats 3 --out "$root/plan.json"
sh ci/run_receiver_checks.sh /reports/receivers "$root/jobs"
uv run --frozen copperloop experiment readback "$root/plan.json" /reports/receivers \
  "$root/jobs" --out "$root/study"
```

The readback command targets these three frozen scripts and checks their initial design output against [the earlier controls](../v21/README.md). The general `experiment audit` command continues to accept other declared participants. Do not infer absence of checking from a missing trace for an arbitrary participant.
