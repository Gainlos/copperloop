"""Compare each planned intervention against exactly the same full stockroom."""

from pathlib import Path

import numpy as np

from ..blind.workorder import digest
from ..docking.contract import pin
from ..netsearch import instrument
from ..netsearch import inventory as inv
from ..stockaudit import catalog, compute
from ..transferlab.contract import need
from . import client

ALL = (*catalog.ARMS, *client.METHODS)
SELECTIONS = ("balanced", "directed")
SCORES = ("forecast", "minimal")
PAIRS = (
    ("free8", "balanced"),
    ("balanced", "directed"),
    ("free8", "directed"),
    ("free12", "directed"),
    ("directed", "forecast"),
    ("forecast", "minimal"),
    ("free8", "minimal"),
)


def identity(folder):
    return dict(
        prior=pin(inv.selected()),
        client=digest(Path(client.__file__).read_bytes()),
        driver=digest(Path(__file__).read_bytes()),
        plan=digest((folder / "PLAN.md").read_bytes()),
        methods=list(ALL),
        pairs=list(map(list, PAIRS)),
        limit=inv.BUDGET,
    )


def profile(method):
    out = []
    model = client.model_of(catalog.FILL)
    for top, d in catalog.CHOICES:
        events = []
        success = True
        for point in (client.CENTER, *client.points(model, method, top, d)):
            values = instrument.measure(top, d, point)
            events.append([list(top), list(d), list(point), list(values)])
            if min(values) < 0:
                success = False
                break
        out.append([len(events), success, pin(events)])
    return out


def sequence(method):
    if method not in SCORES:
        return catalog.rank()
    return tuple(catalog.BY_CHOICE[q] for q in client.sequence(catalog.FILL, method))


def control(a, b, truth):
    good = (a[:, 3] == 0) & (b[:, 3] == 0)
    difference = (b[good, 4] - a[good, 4]).astype(int)
    margins = np.asarray([min(truth[q][:7]) for q in catalog.CHOICES])
    delta = margins[b[good, 0]] - margins[a[good, 0]]
    return dict(
        transitions=compute.paired(a, b),
        joint=int(good.sum()),
        fewer=int(np.sum(difference < 0)),
        more=int(np.sum(difference > 0)),
        terminal_change=int(difference.sum()),
        lower=int(np.sum(delta < 0)),
        higher=int(np.sum(delta > 0)),
        median_delta_mv=round(float(np.median(delta)), 6),
        mean_delta_mv=round(float(delta.mean()), 6),
        worst_delta_mv=round(float(delta.min()), 6),
    )


def evaluate(table, profiles):
    truth = inv.lookup(table)
    available = inv.feasible(table)
    stats = {}
    tables = {}
    for arm in ALL:
        seq = sequence(arm)
        need(sorted(seq) == list(range(len(catalog.CHOICES))), "ranking")
        policy = "directed" if arm in SCORES else arm
        records = profiles[policy]
        data = compute.project(records, seq, available, truth)
        stats[arm] = dict(
            order=pin(seq),
            groups=compute.groups(data, available, truth),
            eligible_errors=sum(
                hit and min(truth[q]) < 0
                for q, (_, hit, _) in zip(catalog.CHOICES, records, strict=True)
            ),
        )
        tables[arm] = data
    pairs = {a + "/" + b: control(tables[a], tables[b], truth) for a, b in PAIRS}
    return dict(stats=stats, pairs=pairs), tables
