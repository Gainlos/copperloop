"""Matched design controls and distinct counterexamples for the native verifier."""

import json
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from hashlib import sha256

from ..functional.grade import engines, write_json
from . import solver
from .contract import PROTOCOL, TASKS
from .grade import evaluate

FAULTS = {"open": "D01", "short": "D01", "collision": "D01", "unknown": "D01", "stock": "D02"}


def counterexample(name, controls):
    data = deepcopy(controls["joint"])
    if name == "open":
        data["tracks"].pop(0)
    elif name == "short":
        data["tracks"].append(dict(net="VIN", layer="F.Cu", points=[[3, 8], [3, 14]]))
    elif name == "collision":
        # Place two bodies within the mechanical keepout. Adapt the copper too.
        x, y, _ = data["place"]["R2"]
        r, _, _ = data["place"]["R1"]
        data["place"]["R2"] = [r + 8, y, "V"]
        for t in data["tracks"]:
            for p in t["points"]:
                if p[0] == x:
                    p[0] = r + 8
    elif name == "unknown":
        data["bom"]["R1"] = "out-of-stock"
    elif name == "stock":
        data = dict(solver._layout(("RCCC",)), bom=dict(R1="5.1k", C1="68n", C2="68n", C3="68n"))
    else:
        raise ValueError("Unknown fault")
    return data


def plan():
    trials = []
    metadata = {}
    for key, brief in TASKS.items():
        controls, counts = solver.solve(brief)
        metadata[key] = dict(
            search=counts,
            requirements_sha256=sha256(
                json.dumps(brief.public(), sort_keys=True).encode()
            ).hexdigest(),
        )
        for arm, design in controls.items():
            trials.append(dict(task=key, arm=arm, design=design))
        for fault, selected in FAULTS.items():
            if key == selected:
                trials.append(dict(task=key, arm=fault, design=counterexample(fault, controls)))
    return dict(protocol=PROTOCOL, tasks=metadata, trials=trials, models=0)


def run(out, workers):
    versions = engines()
    study = plan()
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "plan.json", dict(**study, engines=versions))

    def trial(row):
        key, arm = row["task"], row["arm"]
        folder = out / key / arm
        folder.mkdir(parents=True)
        write_json(folder / "design.json", row["design"])
        r = evaluate(TASKS[key], folder / "design.json", folder / "evidence", versions=versions)
        print(key, arm, r["status"], r.get("reason", ""), flush=True)
        return r["status"]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        statuses = list(pool.map(trial, study["trials"]))
    return 2 if "runtime_error" in statuses else 0
