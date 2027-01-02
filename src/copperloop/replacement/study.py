"""Five policies and narrowly targeted mutations of one feasible assembly plan."""

from copy import deepcopy

from ..functional.grade import engines, write_json
from ..suite.pack import digest
from . import assembly, assessment, grade, spec


def pose(key, sku):
    cathode = assembly.expected(key)["GND"]
    side = spec.CATALOG[sku].cathode_side
    return [
        sku,
        next(
            deg for deg, axis in spec.ANGULAR.items() if [v * 1000 * side for v in axis] == cathode
        ),
    ]


def assignment(policy):
    stock = {sku: p.stock for sku, p in spec.CATALOG.items()}
    result = {}
    for key in spec.BASES:
        if policy == "unchanged":
            result[key] = pose(key, "ORIG")
            continue
        viable = []
        for sku, part in spec.CATALOG.items():
            if stock[sku] < spec.LOT:
                continue
            _, rotation = pose(key, sku)
            point = assessment.branch(key, sku, rotation, assembly.expected(key))
            if policy != "cheapest" and not all(point["gates"].values()):
                continue
            viable.append((part.cents, sku))
        _, sku = min(viable)
        result[key] = pose(key, sku)
        if policy == "sequential":
            stock[sku] -= spec.LOT
    return result


def controls():
    choices = {arm: assignment(arm) for arm in ("unchanged", "cheapest", "local", "sequential")}
    witness = assessment.census()["solutions"][0]["allocation"]
    choices["joint"] = witness
    for label, delta in (("perpendicular", 90), ("backwards", 180)):
        fault = deepcopy(witness)
        fault["L02"][1] = (fault["L02"][1] + delta) % 360
        choices[label] = fault
    for label, key, sku in [
        ("height", "L01", "BX2"),
        ("rating", "L01", "BX4"),
        ("contacts", "L01", "BX5"),
        ("scarce", "L01", "BX7"),
        ("over_budget", "L01", "BX6"),
    ]:
        choices[label] = witness | {key: pose(key, sku)}
    choices["dim"] = dict(L01=pose("L01", "BX1"), L02=pose("L02", "BX3"), L03=pose("L03", "BX2"))
    choices["unlinked"] = witness
    return choices


def plan():
    return dict(
        protocol=spec.PROTOCOL,
        models=0,
        requirements_sha256=digest(spec.public()),
        assignments=controls(),
        malformed=["unlinked"],
        submissions_per_arm=1,
    )


def run(demos, out):
    grade.separate(demos, out)
    versions = engines()
    out.mkdir(parents=True, exist_ok=False)
    data = plan()
    write_json(out / "plan.json", dict(**data, engines=versions))
    prepared = grade.prepare(demos, out / "original")
    good = True
    for arm, choices in data["assignments"].items():
        folder = out / arm
        folder.mkdir()
        assembly.write(folder, choices, mismatch=arm == "unlinked")
        report = grade.evaluate(
            demos, folder, folder / "evidence", prepared=prepared, versions=versions
        )
        print(arm, report["status"], report.get("reason", report.get("failed")), flush=True)
        good &= report["passed"] is (arm == "joint")
    return good
