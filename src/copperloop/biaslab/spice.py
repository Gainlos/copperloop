"""Generate numerical decks only. No user-provided circuit or expression is run."""

import hashlib
import json
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

if __package__:
    from . import cases
else:
    sys.path.insert(0, str(Path(__file__).parent))
    import cases


def deck(spec, scenarios, step):
    cases.demand(step in cases.STEPS and 1 <= len(scenarios) <= 9, "grid")
    cases.demand(
        set(spec) == {"C20", *(f"R{i}" for i in range(30, 38))}
        and all(type(v) in (int, float) and 1e-10 <= v <= 1e7 for v in spec.values()),
        "numeric parts",
    )
    rows = [
        "* isolated accessory discharge",
        "Vreference ref 0 1.242",
        ".options method=gear maxord=2 reltol=1e-7 abstol=1e-13 vntol=1e-9",
    ]
    names = []
    nodes = {
        "A2_OUT": "o",
        "A2_SENSE": "s",
        "A2_LOW": "l",
        "A2_HIGH": "h",
        "REF_LOW": "ref",
        "REF_HIGH": "ref",
        "GND": "0",
        "SYS5": "v",
    }
    for i, case in enumerate(scenarios):
        cases.demand(case in cases.cases(), "scenario")
        rows.extend(
            [
                f"Vs{i} v{i} 0 {case['mv']}m",
                f"Iload{i} o{i} 0 {case['leak_ua']}u",
                f"Co{i} o{i} 0 {cases.capacitance(spec, case):.13g} IC={cases.initial(spec, case):.13g}",
            ]
        )
        if case["mode"] == "held":
            rows.append(f"Rshort{i} o{i} 0 1")
        for k in range(30, 38):
            ref = f"R{k}"
            a, b = (
                nodes[j] if nodes[j] in ("ref", "0") else nodes[j] + str(i) for j in cases.PINS[ref]
            )
            rows.append(f"{ref}_{i} {a} {b} {spec[ref]:.13g}")
        names.extend(f"{letter}{i}" for letter in "oslh")
    rows.extend(
        [
            ".save " + " ".join(f"v({k})" for k in names),
            ".control",
            "set numdgt=16",
            "set wr_singlescale",
            "set wr_vecnames",
            f"tran {step}u 25000u 0 {step}u uic",
            "wrdata output.tsv " + " ".join(names),
            "quit",
            ".endc",
            ".end",
            "",
        ]
    )
    return "\n".join(rows).encode("ascii"), names


def sample(stream, names):
    cases.demand(stream.readline().split() == ["time", *names], "column names")
    result = [[] for _ in range(len(names) // 4)]
    last = None
    tick = 0
    for line in stream:
        row = list(map(float, line.split()))
        cases.demand(
            len(row) == len(names) + 1 and all(map(math.isfinite, row)), "simulation number"
        )
        t = row[0] * 1e6
        cases.demand(
            (last is None and 0 <= t < 50) or (last is not None and t > last[0]), "chronology"
        )
        while tick < len(cases.TICKS) and cases.TICKS[tick] <= t + 1e-7:
            ratio = (cases.TICKS[tick] - last[0]) / (t - last[0])
            for i, values in enumerate(result):
                start = 4 * i + 1
                values.append(
                    [
                        round((last[k] + ratio * (row[k] - last[k])) * 1e6)
                        for k in range(start, start + 4)
                    ]
                )
            tick += 1
        row[0] = t
        last = row
    cases.demand(tick == len(cases.TICKS) and abs(last[0] - 25000) < 1e-5, "incomplete simulation")
    return result


def simulate(spec, batch, step):
    source, names = deck(spec, batch, step)
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder)
        (path / "probe.cir").write_bytes(source)
        result = subprocess.run(
            ["ngspice", "-n", "-b", "probe.cir"], capture_output=True, cwd=folder, timeout=40
        )
        cases.demand(
            result.returncode == 0
            and b"ngspice-44.2 done" in result.stdout
            and not re.search(
                rb"error|aborted|failed|too small|singular matrix", result.stderr, re.I
            ),
            "solver",
        )
        with (path / "output.tsv").open("r") as stream:
            traces = sample(stream, names)
    return dict(deck=hashlib.sha256(source).hexdigest(), batch=traces)


def main():
    spec = json.loads(Path("network.json").read_text())["values"]
    rows = cases.cases()
    standard = {
        str(step): [simulate(spec, rows[i : i + 9], step) for i in range(0, len(rows), 9)]
        for step in cases.STEPS
    }
    negative = {
        label: simulate({**spec, **change}, cases.controls(), 5)
        for label, change in cases.probes().items()
    }
    print(json.dumps(dict(grid=standard, probes=negative), separators=(",", ":")))


if __name__ == "__main__":
    main()
