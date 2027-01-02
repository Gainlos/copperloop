"""Resolve each decision against a complete discrete oracle, independently of the client."""

from collections import Counter
from statistics import median

from ..blindprobe import instrument, transfer
from ..docking.contract import pin
from ..leverlab import check
from ..transferlab.contract import need
from . import study


def ground():
    points = study.LEVELS
    passing = []
    for x in points:
        full, _ = check.compute(study.design(x))
        check.close(full, study.measurement(x))
        if min(full) >= 0:
            passing.append(x)
    jobs = study.population()
    for i, x in enumerate(points):
        distances = {
            points.index(q): 3 - sum(a == b for a, b in zip(x, q, strict=True)) for q in passing
        }
        low = min(distances.values())
        need(
            jobs[study.KEYS[i]]
            == dict(minimum=low, targets=[k for k, v in distances.items() if v == low]),
            "oracle",
        )
    return jobs


def summarize(rows):
    first = [v["first"] for v in rows if v["first"] is not None]
    return dict(
        total=len(rows),
        functional=len(first),
        minimal=sum(r["passed"] for r in rows),
        excess=sum(r["status"] == "extra" for r in rows),
        unresolved=sum(r["status"] == "deferred" for r in rows),
        probes=sum(r["probes"] for r in rows),
        exhausted=sum(r["exhausted"] for r in rows),
        median_first=median(first) if first else None,
        targets=len({v["decision"] for v in rows if v["decision"] is not None}),
    )


def entry(key, row, job):
    meter = study.meter(key)
    meter.ask("open_order", {})
    points = row["points"]
    chosen = row["decision"]
    need(
        type(points) is list
        and len(points) <= instrument.LIMIT
        and all(type(n) is int and 0 <= n < len(study.LEVELS) for n in points),
        "trials",
    )
    for i in points:
        meter.ask("probe", dict(levels=list(study.LEVELS[i])))
    if chosen is None:
        meter.ask("defer", {})
        edits = None
    else:
        need(type(chosen) is int and 0 <= chosen < len(study.LEVELS), "goal")
        x = study.LEVELS[chosen]
        meter.ask("accept", dict(levels=list(x)))
        edits = sum(a != b for a, b in zip(x, meter.origin, strict=True))
    need(pin(study.compact(meter.ledger)) == pin(row), "record")
    first = next((i for i, v in enumerate(meter.observations.values()) if min(v) >= 0), None)
    need((first is None) == (chosen is None), "lost pass")
    minimal = chosen in job["targets"]
    return dict(
        minimum=job["minimum"],
        first=first,
        edits=edits,
        decision=chosen,
        probes=len(points),
        passed=minimal,
        status="minimal" if minimal else "deferred" if chosen is None else "extra",
        exhausted=chosen is None and len(points) == instrument.LIMIT,
    )


def evaluate(grid, jobs):
    arms = instrument.ARMS
    need(
        grid.keys() == jobs.keys() and all(set(row) == set(arms) for row in grid.values()),
        "population",
    )
    scores = {k: {a: entry(k, t[a], jobs[k]) for a in arms} for k, t in grid.items()}
    strata = {}
    for a in arms:
        rows = [g[a] for g in scores.values()]
        strata[a] = dict(
            overall=summarize(rows),
            by_count=[summarize([v for v in rows if v["minimum"] == n]) for n in range(4)],
        )
    paired = Counter()
    for g in scores.values():
        won = [a for a in ("walk", "linear") if g[a]["passed"]]
        paired["both" if len(won) == 2 else won[0] if won else "neither"] += 1
    return dict(strata=strata, paired=dict(paired)), scores


def compare(spec, batches, grid):
    replay, different = transfer.paired(spec, batches, study.meter)
    errors = Counter()
    mismatches = []
    for i, b in enumerate(batches):
        for key, session in b["sessions"].items():
            name, arm = key.split("-")
            status = replay[i][key]["status"]
            if status in ("runtime", "timeout"):
                errors[status] += 1
            elif pin(study.compact(session["ledger"])) != pin(grid[name][arm]):
                mismatches.append([i, key])
    return dict(
        sessions=sum(len(v["sessions"]) for v in batches),
        changed=different,
        runtime=errors["runtime"],
        timeout=errors["timeout"],
        mismatches=mismatches,
    )


def steps(job, row):
    indexes = [study.KEYS.index(job), *row["points"]]
    return [
        dict(
            levels=study.LEVELS[i],
            parts=study.design(study.LEVELS[i]),
            reserves=study.measurement(study.LEVELS[i]),
            chosen=i == row["decision"],
        )
        for i in indexes
    ]
