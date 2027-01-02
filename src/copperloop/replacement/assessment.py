"""Keep physical feasibility, blocked probes, procurement and electrical faults separate."""

from collections import Counter
from itertools import product

from ..indicator import electrical
from ..indicator.spec import ORDERS
from ..suite.pack import require
from . import assembly, spec


def branch(key, sku, angle, lands, *, values=None, folder=None, crosscheck=False):
    part = spec.CATALOG[sku]
    order = ORDERS[key]
    fit = assembly.fit(lands, part, angle, crosscheck=crosscheck)
    gates = dict(height=part.height <= spec.HEIGHT[key], contacts=fit["landed"])
    record = dict(sku=sku, angle=angle, coverage=fit["min_fraction"], gates=gates)
    if not fit["landed"]:
        require(values is None, "measurements_without_connection")
        return dict(**record, values=None)
    kwargs = dict(
        led=part.bin_id, resistor=spec.BASES[key]["patch"]["resistor"], reverse=fit["reverse"]
    )
    if folder:
        result = electrical.simulate(order, **kwargs, out=folder)
    else:
        result = electrical.interpret(order, **kwargs, observations=values)
    gates.update({k: v for k, v in result["gates"].items() if k != "stock"})
    measurements = result["measurements"]
    peak = max(m["current_a"] for m in measurements if m["phase"] == "on")
    gates["led_rating"] = peak * 1e6 <= part.rating_ua
    reference = electrical.interpret(order, **kwargs)["measurements"]
    predicted = max(m["current_a"] for m in reference if m["phase"] == "on")
    agreement = result["agreement"] and gates["led_rating"] == (predicted * 1e6 <= part.rating_ua)
    return dict(
        **record,
        values=[m["current_a"] for m in measurements],
        peak_a=peak,
        on_margin=result["on_margin"],
        agreement=agreement,
        max_error_a=round(result["max_error_a"], 14),
    )


def allocation(assignment):
    counts = Counter(sku for sku, _ in assignment.values())
    demand = {sku: n * spec.LOT for sku, n in counts.items()}
    total = sum(spec.CATALOG[sku].cents * n for sku, n in demand.items())
    shortage = {
        sku: n - spec.CATALOG[sku].stock for sku, n in demand.items() if n > spec.CATALOG[sku].stock
    }
    return dict(
        total_cents=total,
        shortage=shortage,
        demand=demand,
        gates=dict(stock=not shortage, budget=total <= spec.BUDGET),
    )


def verdict(assignment, boards):
    require(assignment.keys() == boards.keys() == spec.BASES.keys(), "missing_project")
    purchase = allocation(assignment)
    failed = [f"{k}/{g}" for k, b in boards.items() for g, ok in b["gates"].items() if not ok]
    failed.extend(g for g, ok in purchase["gates"].items() if not ok)
    measurements = sum(len(b["values"] or []) for b in boards.values())
    conflicts = sum(not b.get("agreement", True) for b in boards.values())
    status = (
        "verification_conflict"
        if conflicts
        else "assembly_failure"
        if any(not b["gates"]["contacts"] or not b["gates"]["height"] for b in boards.values())
        else "electrical_failure"
        if any("/" in k for k in failed)
        else "procurement_failure"
        if failed
        else "pass"
    )
    return dict(
        status=status,
        passed=None if conflicts else not failed,
        failed=failed,
        measurements=measurements,
        conflicts=conflicts,
        purchase=purchase,
        boards=boards,
    )


def candidates(key):
    rows = {}
    for choice in product(spec.CATALOG, spec.ANGULAR):
        rows[choice] = branch(key, *choice, assembly.expected(key), crosscheck=True)
    return rows


def census():
    tables = {k: candidates(k) for k in spec.BASES}
    eligible = {
        k: [item for item, r in table.items() if all(r["gates"].values())]
        for k, table in tables.items()
    }
    solutions = []
    counts = Counter()
    for sequence in product(*eligible.values()):
        assignment = dict(zip(tables, sequence, strict=True))
        payment = allocation(assignment)
        counts["local"] += 1
        available = payment["gates"]["stock"]
        affordable = payment["gates"]["budget"]
        counts["stock"] += available
        counts["budget"] += affordable
        if available and affordable:
            solutions.append(
                dict(
                    total_cents=payment["total_cents"],
                    allocation={k: list(v) for k, v in assignment.items()},
                )
            )
    solutions.sort(key=lambda r: r["total_cents"])
    return dict(
        method="factorized_analytical",
        catalogue=len(spec.CATALOG),
        combinations=(len(spec.ANGULAR) * len(spec.CATALOG)) ** len(tables),
        eligible={k: [list(v) for v in rows] for k, rows in eligible.items()},
        **counts,
        solutions=solutions,
    )
