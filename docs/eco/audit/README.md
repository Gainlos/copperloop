# Parallel board checks with byte-identical reports

[中文说明](../../zh.md) · [Frozen input](../factorial/summary.json) · [Timings and output digests](timings.json) · [Measurement script](measure.py)

For the four-board factorial report, median elapsed time fell from
**53.02 s to 29.17 s** on one development machine (1.82× speedup).
This measures offline report generation, including Python startup, evidence
checks and HTML rendering. It excludes model requests, routing and DRC.

| Workers | Run 1 (s) | Run 2 (s) | Run 3 (s) | Median elapsed (s) | Median CPU (s) |
|---|---:|---:|---:|---:|---:|
| 1 | 53.02 | 52.86 | 53.77 | 53.02 | 52.98 |
| 4 | 28.33 | 29.17 | 29.29 | 29.17 | 66.22 |

Each measurement used a fresh CLI process with Python 3.14.4 on
Darwin arm64. The three four-worker runs came first,
then the three serial runs. CPU is user plus system time reported by
/usr/bin/time. Other work on the host and process startup affect the
measurements. Parallel execution trades more total CPU time for lower
latency. Use one worker on resource-constrained machines.

## Evidence boundaries

The parent validates the design and controls the list of boards. Each
worker receives one case and its protocol, regenerates the probe schedule,
checks every proposal and response in order and reconstructs per-pair
statistics. No decisions or scores are cached across boards. The parent
consumes results in manifest order and only then computes the pooled results.
A missing session still fails the whole audit.

All six outputs also matched v0.7.20 on both index.html and statistics.json.
The original 76 starts, six-pair probe, four-submission limit, 480 recorded
submissions and 64 distinct proposals are unchanged. Physical replay runs
separately after the archive passes validation.

## Reproduce from the repository root

~~~sh
uv run copperloop eco report docs/eco/factorial/summary.json --audit-jobs 1
uv run copperloop eco report docs/eco/factorial/summary.json --audit-jobs 4
uv run python docs/eco/audit/measure.py
uv run copperloop eco replay docs/eco/factorial/summary.json
~~~

The timing script needs a Unix /usr/bin/time with the -p option. It rejects
output drift and prints fresh timings as JSON. Report and replay default to
four workers for paired comparisons, bounded by the number of boards.
Direct solver studies reuse their --jobs value. A single board stays in the
parent process. KiCad and the pinned board cache are only needed for replay.
