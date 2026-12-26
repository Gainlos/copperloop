"""Paired objectives measured on saved placements and independently probed tracks."""

from shapely import LineString, union_all

from .board import courtyard, footprint
from .fixtures import CIRCUITS, RANGES
from .generate import LocalTask

GROUPS = {"switch": ["L1", "D2", "C4"], "feedback": ["R3", "R4", "R5"]}


def geometry(root, groups=GROUPS):
    first, second = groups.values()
    shapes = {ref: courtyard(footprint(root, ref)) for refs in groups.values() for ref in refs}
    return min((shapes[a].distance(shapes[b]), a, b) for a in first for b in second)


def crowded(nets):
    """Centerline mm within 1 mm of a different net, counted once per affected net."""
    traces = [union_all([LineString([a, b]) for _, a, b, _ in n["tracks"]]) for n in nets.values()]
    return sum(
        line.intersection(union_all(traces[:i] + traces[i + 1 :]).buffer(1.0, quad_segs=16)).length
        for i, line in enumerate(traces)
    )


def measurements(root, task, probe):
    bounds = union_all([courtyard(footprint(root, ref)) for ref in task.refs]).bounds
    x, y, u, v = bounds
    gap, a, b = geometry(root, brief(task)["groups"])
    complete = probe and probe["connected"]
    raw = dict(
        area=round((u - x) * (v - y), 6),
        gap=round(gap, 6),
        wire=probe["total"] if complete else None,
        crowded=round(crowded(probe["nets"]), 6) if complete else None,
    )
    return dict(raw=raw, closest=[a, b], bounds=[round(c, 6) for c in bounds])


# Each pair lists the zero-credit and full-credit measurement, in that order.
SCALES = {"area": [220, 145], "gap": [0, 5], "wire": [40, 25], "crowded": [6, 0]}
WEIGHTS = {
    "compact": dict(area=55, gap=10, wire=25, crowded=10),
    "separate": dict(area=10, gap=55, wire=10, crowded=25),
}
TARGET = 75


def scales(task):
    if isinstance(task, LocalTask):
        return task.ranges
    return RANGES.get(task.board, SCALES)


def brief(task):
    return dict(
        profile=task.profile,
        weights=WEIGHTS[task.profile],
        zero_full=scales(task),
        target=TARGET,
        groups=(
            {"A": list(task.groups[0]), "B": list(task.groups[1])}
            if isinstance(task, LocalTask)
            else CIRCUITS.get(task.board, GROUPS)
        ),
        crowding_radius_mm=1.0,
    )


def evaluate(metrics, profile, feasible, ranges=SCALES):
    raw = metrics["raw"]
    normalized = {}
    for key, (zero, full) in ranges.items():
        value = raw[key]
        normalized[key] = None if value is None else min(1, max(0, (value - zero) / (full - zero)))

    def total(weights):
        if not feasible:
            return 0
        return round(sum(weights[k] * v for k, v in normalized.items()), 3)

    scores = {name: total(weights) for name, weights in WEIGHTS.items()}
    return dict(
        **metrics,
        profile=profile,
        feasible=feasible,
        scores=scores,
        points={
            k: round((normalized[k] or 0) * w, 3) if feasible else 0
            for k, w in WEIGHTS[profile].items()
        },
    )


def dominates(a, b):
    """Compare measured values before clipping credit at the scale endpoints."""
    diffs = [(a[k] - b[k]) * (full - zero) for k, (zero, full) in SCALES.items()]
    return min(diffs) >= 0 and max(diffs) > 0


def comparisons(rows):
    """Paired rescoring of retained plans and the observed feasible Pareto frontier."""
    results = {}
    for first, second in (("P10", "P11"), ("P12", "P13")):
        retained = {}
        candidates = []
        for row in rows:
            key = row["case"]
            if key not in (first, second) or row["error"]:
                continue
            mode = row["mode"]
            for n, a in enumerate(row["attempts"], 1):
                m = a["trade"]
                if n == row["selected"]:
                    retained.setdefault(mode, {})[m["profile"]] = dict(
                        feasible=m["feasible"], scores=m["scores"]
                    )
                if m["feasible"]:
                    candidates.append(
                        dict(case=key, mode=mode, attempt=n, raw=m["raw"], scores=m["scores"])
                    )
        if not retained:
            continue
        for pair in retained.values():
            if len(pair) != 2 or not all(x["feasible"] for x in pair.values()):
                pair["reversal"] = None
            else:
                c, s = pair["compact"]["scores"], pair["separate"]["scores"]
                pair["reversal"] = c["compact"] > s["compact"] and s["separate"] > c["separate"]
        unique = {tuple(m["raw"][k] for k in SCALES): m for m in reversed(candidates)}
        front = [
            m
            for m in unique.values()
            if not any(dominates(n["raw"], m["raw"]) for n in unique.values())
        ]
        results[first] = dict(
            cases=[first, second],
            policies=retained,
            feasible=len(candidates),
            distinct=len(unique),
            frontier=sorted(front, key=lambda m: m["raw"]["area"]),
        )
    return results
