"""Generate independent ngspice decks from physical terminal choices."""

import hashlib
import json
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

if __package__:
    from ..leverlab import fixture as f
else:
    sys.path.insert(0, str(Path(__file__).parent))
    import fixture as f


def deck(cases, topology):
    supply, return_to, upper = topology
    rows = [
        "* connector and comparator reference test",
        "Vp v12 0 12",
        "Vq v5 0 5",
        ".options reltol=1e-8 abstol=1e-14",
    ]
    cols = []
    for k, (values, r, ext) in enumerate(cases):
        nodes = {"GND": "0", "V5": "v5", "V12": "v12", "HIGH": f"h{k}", "LOW": f"l{k}"}
        link = f"pin{k}"
        sense = f"sense{k}"
        lo = nodes["LOW"]
        hi = nodes["HIGH"]
        edges = [
            ("v12", link),
            (link, sense),
            (sense, "0"),
            (nodes[supply], lo),
            (lo, "0"),
            (nodes[upper], hi),
            (hi, nodes[return_to]),
        ]
        for j, ((a, b), v) in enumerate(zip(edges, values, strict=True), 1):
            rows.append(f"R{j}_{k} {a} {b} {v:.11g}")
        if r is None:
            rows.append(f"Vm{k} dummy{k} 0 0")
        elif r == 0:
            rows.append(f"Vm{k} {link} 0 0")
        else:
            rows.extend(
                [f"Vm{k} {link} in{k} 0", f"Rt{k} in{k} out{k} {r}", f"Ve{k} out{k} 0 {ext}"]
            )
        cols.extend([f"v({link})", f"v({sense})", f"v({lo})", f"v({hi})", f"i(vm{k})"])
    rows.extend(
        [
            ".control",
            "set numdgt=14",
            "set wr_vecnames",
            "set wr_singlescale",
            "dc Vp 11.4 12.6 1.2 Vq 4.75 5.25 0.5",
            "wrdata points.tsv v(v12) v(v5) " + " ".join(cols),
            "quit",
            ".endc",
            ".end",
            "",
        ]
    )
    return "\n".join(rows).encode("ascii"), cols


def run(cases, topology):
    data, cols = deck(cases, topology)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "circuit.cir").write_bytes(data)
        p = subprocess.run(
            ["ngspice", "-n", "-b", "circuit.cir"], cwd=root, timeout=12, capture_output=True
        )
        if (
            p.returncode
            or b"ngspice-44.2 done" not in p.stdout
            or re.search(rb"singular|abort|failed|error", p.stderr, re.I)
        ):
            raise ValueError("spice")
        names, *rows = (root / "points.tsv").read_text().splitlines()
        if names.split()[1:] != ["v(v12)", "v(v5)", *cols] or len(rows) != 4:
            raise ValueError("columns")
        result = []
        for i, line in enumerate(rows):
            nums = list(map(float, line.split()))
            if (
                len(nums) != 3 + len(cols)
                or not all(map(math.isfinite, nums))
                or abs(nums[1] - f.SUPPLY[i % 2]) > 1e-7
                or abs(nums[2] - f.RAIL[i // 2]) > 1e-7
            ):
                raise ValueError("sweep")
            result.append([round(x * 1e9) for x in nums[3:]])
    return dict(deck=hashlib.sha256(data).hexdigest(), nano=result)


def capture(topology, design):
    cases = list(f.corners(design))
    return dict(
        topology=topology,
        design=design,
        groups=[run(cases[j : j + 64], topology) for j in range(0, len(cases), 64)],
    )


if __name__ == "__main__":
    inputs = json.loads(Path("jobs.json").read_bytes())
    print(json.dumps([capture(*task) for task in inputs], separators=(",", ":")))
