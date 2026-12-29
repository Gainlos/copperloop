"""Time the frozen offline report in fresh CLI processes and reject any output drift."""

import argparse
import json
import os
import platform
import statistics
import subprocess
import tempfile
from hashlib import sha256
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
PANEL = "docs/eco/factorial/summary.json"


def sample(folder, timing):
    (output,) = folder.glob("bench-*")
    times = {}
    for line in timing.splitlines():
        words = line.split()
        if len(words) == 2 and words[0] in ("real", "user", "sys"):
            times[words[0]] = float(words[1])
    if set(times) != {"real", "user", "sys"}:
        raise ValueError("Expected /usr/bin/time -p output")
    hashes = {
        name: sha256((output / name).read_bytes()).hexdigest()
        for name in ("statistics.json", "index.html")
    }
    return times, hashes


def summarize(samples):
    runs = {"4": [], "1": []}
    reference = None
    for workers, (times, hashes) in samples:
        if reference is None:
            reference = hashes
        if reference != hashes:
            raise ValueError("Report content changed between runs")
        runs[str(workers)].append(times)
    medians = {k: statistics.median(t["real"] for t in trials) for k, trials in runs.items()}
    return dict(
        input=PANEL,
        system=platform.system(),
        architecture=platform.machine(),
        python=platform.python_version(),
        seconds=runs,
        median_elapsed=medians,
        speedup=round(medians["1"] / medians["4"], 3),
        sha256=reference,
    )


def measure(repeats):
    with tempfile.TemporaryDirectory() as tmp:
        for workers in (4, 1):
            for i in range(repeats):
                folder = Path(tmp) / f"{workers}-{i}"
                proc = subprocess.run(
                    [
                        "/usr/bin/time",
                        "-p",
                        "copperloop",
                        "eco",
                        "report",
                        PANEL,
                        "--audit-jobs",
                        str(workers),
                        "--out",
                        str(folder),
                    ],
                    cwd=ROOT,
                    env=dict(os.environ, LC_ALL="C"),
                    capture_output=True,
                    text=True,
                )
                if proc.returncode:
                    raise RuntimeError(proc.stderr)
                yield workers, sample(folder, proc.stderr)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--repeats", type=int, choices=range(1, 11), default=3)
    args = parser.parse_args()
    print(json.dumps(summarize(measure(args.repeats)), indent=2))
