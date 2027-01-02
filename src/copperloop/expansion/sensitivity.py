"""Counterfactual gate omissions on the recorded, numerically reviewed P01 catalogue."""

from collections import Counter
from itertools import combinations

from ..functional.grade import write_json
from ..suite.pack import digest, require
from . import precision, spec, study

GATES = ("existing", "addition", "startup", "near_short", "accessory_fault", "purchase")
PROTOCOL = "copperloop-catalogue-sensitivity-1"


def subsets():
    for k in range(len(GATES) + 1):
        yield from combinations(GATES, k)


def evaluate(rows):
    expected = study.population()
    require([r["id"] for r in rows] == list(expected), "Missing, reordered or duplicated designs")
    failed = {}
    nominal = []
    correct = []
    for r in rows:
        key = r["id"]
        source = expected[key]
        require(
            (r["tap"], r["r"], r["c"])
            == (source["netlist"]["R3"][0], source["bom"]["R3"], source["bom"]["C3"]),
            "Wrong catalogue item",
        )
        demand = spec.purchase(spec.base()["bom"] | source["bom"])
        require(
            r["eligible"] is (not demand["shortage"] and demand["within_budget"]),
            "Purchase result changed",
        )
        gates = dict(**r["gates"], purchase=r["eligible"])
        require(
            set(r["gates"]) == set(GATES[:-1])
            and all(type(v) is bool for v in gates.values())
            and r["passed"] is all(gates.values())
            and type(r["nominal"]) is bool
            and (r["nominal"] or not r["passed"]),
            "Missing, contradictory or unresolved grade",
        )
        if r["passed"]:
            correct.append(r)
        else:
            failed[key] = {g for g in gates if not gates[g]}
            if r["nominal"] and r["eligible"]:
                nominal.append(key)
    require(correct and failed, "Both outcomes required")
    experiments = []
    for retain in subsets():
        admitted = [k for k, faults in failed.items() if faults.isdisjoint(retain)]
        experiments.append(
            dict(
                retain=list(retain), false_accepts=len(admitted), witness=next(iter(admitted), None)
            )
        )
    omissions = {}
    for gate in GATES:
        faults = [k for k, g in failed.items() if gate in g]
        isolated = [k for k in faults if failed[k] == {gate}]
        omissions[gate] = dict(
            violations=len(faults), sole_failure=len(isolated), witness=next(iter(isolated), None)
        )
    matching = [e["retain"] for e in experiments if not e["false_accepts"]]
    best = min(len(s) for s in matching)
    joint = study.selected()["joint"]
    reference = [
        r
        for r in correct
        if r["tap"] == joint["netlist"]["R3"][0]
        and r["r"] == joint["bom"]["R3"]
        and r["c"] == joint["bom"]["C3"]
    ]
    require(len(reference) == 1, "No unique known matching component pair")
    anchor = reference[0]
    same = Counter(str(int(r["r"] == anchor["r"]) + int(r["c"] == anchor["c"])) for r in correct)
    return dict(
        protocol=PROTOCOL,
        designs=len(rows),
        accepted=len(correct),
        failed=len(failed),
        omissions=omissions,
        subsets=experiments,
        matching=len(matching),
        minimum=[s for s in matching if len(s) == best],
        nominal_only_false_accepts=nominal,
        reference=dict(id=anchor["id"], false_rejects=len(correct) - 1, matching_values=dict(same)),
    )


def build(census, *, out=None, source=None):
    rows = []
    data = precision.review(census, source_archive=source, rows_out=rows)
    require(data["accepted"], "Unresolved catalogue")
    result = dict(**evaluate(rows), review_sha256=digest(data))
    if out:
        out.parent.mkdir(exist_ok=True, parents=True)
        write_json(out, result)
    return result
