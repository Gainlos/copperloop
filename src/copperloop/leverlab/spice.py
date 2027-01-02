"""Independent nodal operating-point checks in a sealed ngspice environment."""

import hashlib
import json
import math
import re
import subprocess
import sys
import tempfile
from pathlib import Path

if __package__:
    from . import fixture as f
else:
    sys.path.insert(0, str(Path(__file__).parent))
    import fixture as f


def deck(cases):
    rows = [
        "* passive front end",
        "Vrail p 0 12",
        "Vlogic l 0 5",
        ".options reltol=1e-8 abstol=1e-14",
    ]
    cols = []
    for i, (values, r, v) in enumerate(cases):
        for n, ((a, b), resistor) in enumerate(
            zip(
                (
                    ("p", "x"),
                    ("x", "y"),
                    ("y", "0"),
                    ("l", "a"),
                    ("a", "0"),
                    ("l", "b"),
                    ("b", "0"),
                ),
                values,
                strict=True,
            )
        ):
            x = a if a in ("p", "l") else a + str(i)
            y = b if b == "0" else b + str(i)
            rows.append(f"R{n}_{i} {x} {y} {resistor:.11g}")
        # Positive terminal current flows out into the lever. The open case
        # uses an unloaded voltage monitor with zero current.
        if r is None:
            rows.append(f"Vm{i} d{i} 0 0")
        elif r == 0:
            rows.append(f"Vm{i} x{i} 0 0")
        else:
            rows.extend([f"Vm{i} x{i} e{i} 0", f"Rt{i} e{i} t{i} {r}", f"Vt{i} t{i} 0 {v}"])
        cols.extend([f"v(x{i})", f"v(y{i})", f"v(a{i})", f"v(b{i})", f"i(vm{i})"])
    rows.extend(
        [
            ".control",
            "set numdgt=14",
            "set wr_vecnames",
            "set wr_singlescale",
            "dc Vrail 11.4 12.6 1.2 Vlogic 4.75 5.25 0.5",
            "wrdata output.tsv v(p) v(l) " + " ".join(cols),
            "quit",
            ".endc",
            ".end",
            "",
        ]
    )
    return "\n".join(rows).encode("ascii"), cols


def run(cases):
    data, cols = deck(cases)
    with tempfile.TemporaryDirectory() as tmp:
        root = Path(tmp)
        (root / "sense.cir").write_bytes(data)
        proc = subprocess.run(
            ["ngspice", "-n", "-b", "sense.cir"], cwd=root, capture_output=True, timeout=12
        )
        if (
            proc.returncode
            or b"ngspice-44.2 done" not in proc.stdout
            or re.search(rb"error|failed|aborted|singular", proc.stderr, re.I)
        ):
            raise ValueError("solver")
        names, *lines = (root / "output.tsv").read_text().splitlines()
        if names.split()[1:] != ["v(p)", "v(l)", *cols] or len(lines) != 4:
            raise ValueError("columns")
        output = []
        for j, line in enumerate(lines):
            raw = list(map(float, line.split()))
            if (
                len(raw) != len(cols) + 3
                or not all(map(math.isfinite, raw))
                or abs(raw[1] - f.SUPPLY[j % 2]) > 1e-7
                or abs(raw[2] - f.RAIL[j // 2]) > 1e-7
            ):
                raise ValueError("sweep")
            output.append([round(x * 1e9) for x in raw[3:]])
    return dict(deck=hashlib.sha256(data).hexdigest(), nano=output)


def capture(design):
    cases = list(f.corners(design))
    return dict(design=design, groups=[run(cases[i : i + 64]) for i in range(0, len(cases), 64)])


if __name__ == "__main__":
    print(json.dumps(dict(measurements=[capture(d) for d in f.PROBES]), separators=(",", ":")))
