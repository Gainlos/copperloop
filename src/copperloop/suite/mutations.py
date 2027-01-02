"""Prelabelled redesigns on the frozen D01–D05 control artifacts."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256

from ..design import grade, solver
from ..design.contract import validate
from ..design.runner import BRIEFS
from ..functional.grade import engines, write_json
from .audit import EXPECTED, read
from .pack import digest, require

PROTOCOL = "copperloop-geometry-pairs-1"
LEGAL = ("source", "renumber", "reverse", "split", "rear", "bend", "parallel")
FAULTS = ("gap", "swap", "spur", "duplicate", "embedded", "retrace")


def transform(base, arm):
    d = deepcopy(base)
    tracks = d["tracks"]
    first = tracks[0]
    left, right = first["points"]
    require(
        first["net"] == "VIN"
        and first["layer"] == "F.Cu"
        and left == [3, 8]
        and right[1] == 8
        and right[0] >= 8,
        "Changed control corridor",
    )
    if arm == "renumber":
        names = {r: f"{r[0]}{99 - i}" for i, r in enumerate(d["netlist"])}
        for k in ("netlist", "place", "bom"):
            d[k] = {names[r]: v for r, v in reversed(d[k].items())}
    elif arm == "reverse":
        tracks.reverse()
        for path in tracks:
            path["points"].reverse()
    elif arm == "split":
        first["points"] = [left, [5, 8], right]
    elif arm == "rear":
        first["layer"] = "B.Cu"
    elif arm == "bend":
        first["points"] = [left, [3, 4], [right[0], 4], right]
    elif arm == "parallel":
        tracks.append(dict(first, layer="B.Cu"))
    elif arm == "gap":
        tracks.pop(0)
    elif arm == "swap":
        first["points"] = [left, [5, 8]]
        tracks.append(dict(first, layer="B.Cu", points=[[5, 8], right]))
    elif arm == "spur":
        tracks.append(dict(first, points=[left, [3, 4]]))
    elif arm == "duplicate":
        tracks.append(dict(first, points=[right, left]))
    elif arm == "embedded":
        tracks.append(dict(first, points=[[4, 8], [6, 8]]))
    elif arm == "retrace":
        first["points"] = [left, [6, 8], [4, 8], right]
    elif arm != "source":
        raise ValueError("Unrecognized transformation")
    return validate(d)


def payload(design):
    return (json.dumps(design, indent=2) + "\n").encode()


def expand(seeds):
    require(seeds.keys() == BRIEFS.keys(), "All five controls required")
    baseline = read(EXPECTED)
    rows = []
    for key in BRIEFS:
        base = seeds[key]
        sha = sha256(payload(base)).hexdigest()
        require(
            digest({"design.json": sha})
            == baseline["design-" + key.lower()]["oracle"]["artifact_sha256"],
            "Different positive control",
        )
        for arm in LEGAL + FAULTS:
            design = transform(base, arm)
            rows.append(
                dict(
                    task=key,
                    arm=arm,
                    expected=arm in LEGAL,
                    submission=sha256(payload(design)).hexdigest(),
                    design=design,
                )
            )
    return rows


def plan(rows, versions):
    return dict(
        protocol=PROTOCOL,
        engines=versions,
        models=0,
        trials=[{k: v for k, v in r.items() if k != "design"} for r in rows],
    )


def run(out, workers):
    versions = engines()
    seeds = {key: solver.solve(brief)[0]["joint"] for key, brief in BRIEFS.items()}
    rows = expand(seeds)
    out.mkdir(exist_ok=False, parents=True)
    write_json(out / "controls.json", seeds)
    write_json(out / "plan.json", plan(rows, versions))

    def one(row):
        task, arm = row["task"], row["arm"]
        folder = out / task / arm
        folder.mkdir(exist_ok=False, parents=True)
        path = folder / "design.json"
        write_json(path, row["design"])
        report = grade.evaluate(BRIEFS[task], path, folder / "evidence", versions=versions)
        print(task, arm, report["status"], report["passed"] == row["expected"], flush=True)
        return report["passed"] is None

    with ThreadPoolExecutor(max_workers=workers) as pool:
        errors = list(pool.map(one, rows))
    return 2 if any(errors) else 0
