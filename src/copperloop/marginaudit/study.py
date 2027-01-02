"""Replay archived tests and score fixed-budget decisions per work order."""

import gzip
import io
import json
from collections import defaultdict
from functools import partial
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..stresstest import runner as source
from ..transferlab.contract import need
from . import participant

s = source.s
ARMS = (*s.client.ARMS, "reserve")


def policy(folder):
    return dict(
        parent=source.LOCK,
        plan=digest((folder / "PLAN.md").read_bytes()),
        participant=digest(Path(participant.__file__).read_bytes()),
        driver=digest(Path(__file__).read_bytes()),
        arms=list(ARMS),
        budget=16,
    )


def observe(case, record, repeat):
    family, name, parts = case
    need(record["case"] == [family, name, list(parts)], "identity")
    width = 7 if family == "lever" else 5
    if family == "lever":
        read = partial(s.meter.lever, parts)
    else:
        settings = s.hub.conditions(s.hub.SELECTED[name.split(".")[0]])
        read = partial(s.meter.hub, settings, parts)
    cache = {tuple(x): v for x, v in record["samples"]}
    origin = cache[s.ORIGIN]
    if repeat:
        need(all(read(x) == v for x, v in cache.items()), "replay")
    points, values = participant.measure(origin, width, read)
    results = {}
    for arm in ARMS:
        if arm == "reserve":
            pts, rows = points, values
        else:
            pts = [tuple(x) for x in record["trials"][arm]["points"]]
            rows = [cache[x] for x in pts]
        need(len(pts) == len(rows) == len(set(pts)) == 16 and s.ORIGIN not in pts, "budget")
        results[arm] = list(map(min, zip(origin, *rows, strict=True)))
    return (name, record["expected"], results), pin([points, values])


def summarize(cases, width, arm):
    escape = false_alarm = missed = over = valid = 0
    worst = 0.0
    witness = None
    groups = defaultdict(list)
    for name, truth, measurements in cases:
        measured = measurements[arm]
        accepted = min(measured) >= 0
        feasible = min(truth) >= 0
        actual = min(truth[:width])
        observed = min(measured[:width])
        escape += accepted and not feasible
        false_alarm += feasible and not accepted
        missed += sum(a < 0 <= b for a, b in zip(truth, measured, strict=True))
        if feasible:
            valid += 1
            err = round(observed - actual, 6)
            over += err > 0
            if err > worst:
                worst = err
                witness = dict(name=name, observed=observed, actual=actual)
        group = name.split(".")[0] if "." in name else "lever"
        groups[group].append((name, feasible, accepted, actual, observed))
    decisions = {}
    for group, items in groups.items():
        ref = max((x for x in items if x[1]), key=lambda x: x[3], default=None)
        pick = max((x for x in items if x[2]), key=lambda x: x[4], default=None)
        if pick is None:
            status = "unresolved" if ref else "infeasible"
        elif not pick[1]:
            status = "escape"
        else:
            status = "optimal" if pick[3] == ref[3] else "suboptimal"
        decisions[group] = dict(
            status=status,
            best=ref and ref[0],
            best_mv=ref and ref[3],
            selected=pick and pick[0],
            actual=pick and pick[3],
            measured=pick and pick[4],
        )
    return dict(
        cases=len(cases),
        feasible=valid,
        escape=escape,
        false_alarm=false_alarm,
        missed=missed,
        over=over,
        worst=worst,
        witness=witness,
        decisions=decisions,
    )


def calculate(folder, repeat=False):
    _, blob = source.load(folder.parent / "v99")
    datasets = {"hub": [], "lever": []}
    hashes = {}
    with gzip.GzipFile(fileobj=io.BytesIO(blob)) as f:
        for case, line in zip(s.population(), f, strict=True):
            row, trace = observe(case, json.loads(line), repeat)
            datasets[case[0]].append(row)
            hashes[case[1]] = trace
    stats = {
        family: {arm: summarize(rows, 7 if family == "lever" else 5, arm) for arm in ARMS}
        for family, rows in datasets.items()
    }
    return dict(protocol=policy(folder), traces=pin(hashes), results=stats)
