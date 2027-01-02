"""Build the small numerical kernel from a trusted source, then drive it with the fixed suite."""

import math
import subprocess
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from ..blind.workorder import digest
from ..transferlab.contract import need
from . import circuit as c

KERNEL = Path(__file__).with_name("switching.c")
SOURCE = "d33550f27f181d21daadb2400b7ceabd04221408ed02b5a11f6792af90327985"


def compile_local(root):
    need(digest(KERNEL.read_bytes()) == SOURCE, "source")
    path = root.resolve() / "step"
    subprocess.run(
        [
            "cc",
            "-O2",
            "-std=c11",
            "-Wall",
            "-Wextra",
            "-Werror",
            "-ffp-contract=off",
            str(KERNEL),
            "-o",
            str(path),
            "-lm",
        ],
        check=True,
        capture_output=True,
        timeout=15,
    )
    return path


def convert(lines):
    values = []
    for line in lines:
        row = [float(x) for x in line.split()[1:]]
        need(all(map(math.isfinite, row)), "nonfinite")
        values.append(row)
    return values


def simulate(binary, case, step, mode=0):
    entry = c.params(case, step, mode)
    result = subprocess.run(
        [str(binary)],
        input=" ".join(map(str, entry)).encode(),
        check=True,
        capture_output=True,
        timeout=15,
    )
    lines = result.stdout.splitlines()
    rows = convert([x for x in lines if x.startswith(b"W ")])
    metrics = convert([x for x in lines if x.startswith(b"E ")])
    trace = convert([x for x in lines if x.startswith(b"T ")])
    need(
        len(rows) == 225
        and len(metrics) == 1
        and len(lines) == 226 + len(trace)
        and len(trace) == (80000 // step + 1 if mode == 1 else 0),
        "output length",
    )
    return dict(case=case, parameters=entry, windows=rows, diagnostics=metrics[0], trace=trace)


def run(binary):
    with ThreadPoolExecutor(max_workers=3) as pool:
        full = list(
            pool.map(
                lambda item: simulate(binary, *item),
                [(case, step) for case in c.suite() for step in (10, 5)],
            )
        )
    return full
