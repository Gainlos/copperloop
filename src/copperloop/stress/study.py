"""New public work order, existing controls and routed nearest misses."""

import json
from concurrent.futures import ThreadPoolExecutor
from hashlib import sha256

from ..design import grade, physical, solver
from ..design.contract import validate
from ..functional.grade import engines, write_json
from . import window
from .brief import ORIGINAL, STRESS
from .enumeration import census

PROTOCOL = "copperloop-supply-stress-1"
WITNESSES = ("joint", "alternate")


def nearest(count, best):
    # Project these three enumerated circuit families onto routable columns.
    # Verify that the labelled graph has not changed, including all part values.
    pattern = {1: ("R",), 2: ("RC",), 3: ("RCC",)}[count]
    data = dict(solver._layout(pattern), bom=best["bom"])
    # Use the census reference IDs. They number all parts consecutively, while
    # the placement heuristic numbers each family separately.
    for field in ("netlist", "place"):
        data[field] = {f"{r[0]}{i}": v for i, (r, v) in enumerate(data[field].items(), 1)}
    routed = validate(data)

    def labelled(nets):
        return {r: sorted(nodes) for r, nodes in nets.items()}

    if labelled(best["netlist"]) != labelled(routed["netlist"]):
        raise ValueError("Nearest miss needs a new layout")
    return routed


def plan():
    designs, stats = solver.solve(STRESS)
    old, _ = solver.solve(ORIGINAL)
    for name in WITNESSES:
        designs["prior_" + name] = old[name]
    for n in (1, 2, 3):
        # Freeze the selected boards after enumeration. The separate census check
        # verifies that they still represent the nearest miss of each part count.
        values = {
            1: {"R1": "100R"},
            2: {"R1": "330R", "C2": "4.7u"},
            3: {"R1": "330R", "C2": "4.7u", "C3": "4.7u"},
        }
        graph = {"R1": ["VIN", "OUT"]} | {f"C{i}": ["GND", "OUT"] for i in range(2, n + 1)}
        designs[f"nearest_{n}"] = nearest(n, dict(bom=values[n], netlist=graph))
    return dict(
        protocol=PROTOCOL,
        models=0,
        search=stats,
        brief_sha256=sha256(json.dumps(STRESS.public(), sort_keys=True).encode()).hexdigest(),
        trials=[dict(task=STRESS.key, arm=k, design=d) for k, d in designs.items()],
    )


def enumerate_all():
    study = plan()
    result = [census(i) for i in (1, 2, 3)]
    for entry in result:
        count = entry["parts"]
        selected = next(r["design"] for r in study["trials"] if r["arm"] == f"nearest_{count}")
        if selected != nearest(count, entry["best"]):
            raise ValueError("Census and routed nearest misses disagree")
    return dict(protocol=PROTOCOL, brief_sha256=study["brief_sha256"], sizes=result)


def run(out, workers):
    versions = engines()
    study = plan()
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "plan.json", dict(**study, engines=versions))

    def trial(row):
        arm = row["arm"]
        folder = out / STRESS.key / arm
        folder.mkdir(parents=True)
        write_json(folder / "design.json", row["design"])
        evidence = folder / "evidence"
        result = grade.evaluate(STRESS, folder / "design.json", evidence, versions=versions)
        print(arm, result["status"], result.get("reason", ""), flush=True)
        if result["passed"]:
            try:
                _, task = physical.inspect(STRESS, row["design"], evidence)
                window.run(task, folder / "diagnostic")
            except (OSError, ValueError, RuntimeError, KeyError, TypeError) as exc:
                write_json(folder / "diagnostic_error.json", dict(reason=type(exc).__name__))
                return "runtime_error"
        return result["status"]

    with ThreadPoolExecutor(max_workers=workers) as pool:
        outcomes = list(pool.map(trial, study["trials"]))
    return 2 if "runtime_error" in outcomes else 0
