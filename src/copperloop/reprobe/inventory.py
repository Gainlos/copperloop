"""Exhaustive discrete lower bounds. Never launch the participant for this audit."""

from collections import Counter
from itertools import product

from ..blind.workorder import canonical, digest
from ..transferlab import electrical
from ..transferlab.contract import need
from . import analytic
from . import contract as c


def profiles(order):
    """A passive port with an unmodified second channel when present."""
    kind = order["kind"]
    i = order["active"]
    counts = Counter()
    valid = []
    for pair in product(analytic.GRID, repeat=2):
        design = dict(zip(c.PARTS, pair, strict=True))
        ports = order["channels"].copy()
        ports[i] = design
        status = electrical.evaluate(kind, ports)["status"]
        counts[status] += 1
        if status == "passed":
            valid.append(design)
    return dict(counts), valid


def surface(order):
    kind = order["kind"]
    counts, valid = profiles(order)
    holds = sorted({pf for pf, _ in c.STARTS[kind]})
    points = []
    for design in valid:
        for index, clk in enumerate(order["clocks"]):
            flags = {}
            for hold in holds:
                schedule = (
                    order["initial"] | dict(zip(c.TIMING, clk, strict=True)) | dict(hold_pf=hold)
                )
                a = analytic.assess(kind, design, schedule)
                flags[str(hold)] = dict(
                    ok=c.good(a), error=round(a["max_error"], 10), kick=round(a["max_kick"], 10)
                )
            points.append(dict(design=design, clock=index, loads=flags))
    return dict(screen=counts, points=points)


def count_edits(order, point):
    design = order["channels"][order["active"]]
    before = [order["initial"][k] for k in c.TIMING]
    return sum(design[k] != point["design"][k] for k in c.PARTS), order["clocks"][
        point["clock"]
    ] != before


def bounds(orders):
    tables = {}
    tasks = {}
    templates = {}
    for name, order in orders.items():
        family = order["kind"]
        i = order["active"]
        shape = [
            order["channels"][i],
            *[ch for n, ch in enumerate(order["channels"]) if n != i],
            order["clocks"],
            order["initial"]["ron_k"],
            order["initial"]["gap_ns"],
        ]
        need(templates.setdefault(family, shape) == shape, "fixture_family")
        if family not in tables:
            tables[family] = surface(order)
        table = tables[family]
        hold = str(order["initial"]["hold_pf"])
        working = [point for point in table["points"] if point["loads"][hold]["ok"]]
        costs = [count_edits(order, p) for p in working]
        need(sum(table["screen"].values()) == len(analytic.GRID) ** 2, "grid")
        minimum = min(costs, default=None)
        tasks[name] = dict(
            valid=len(costs),
            optimal=list(minimum) if minimum else None,
            action=c.action(minimum) if minimum else "review",
        )
    for family, table in tables.items():
        starts = c.STARTS[family]
        rows = table.pop("points")
        stats = Counter(sum(p["loads"][str(pf)]["ok"] for pf, _ in starts) for p in rows)
        table.update(
            fixed_coverage={str(k): v for k, v in sorted(stats.items())},
            surface=digest(canonical(rows)),
            configurations=len(rows),
            fixed_best=max(stats, default=0),
            holds=len({pf for pf, _ in starts}),
            profiles=len(rows) * len({pf for pf, _ in starts}),
        )
    return dict(tables=tables, tasks=tasks)
