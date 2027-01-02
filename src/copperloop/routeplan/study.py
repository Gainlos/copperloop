"""Full inventory comparison using only previous geometry as a planning signal."""

from pathlib import Path

import numpy as np

from ..blind.workorder import digest
from ..docking.contract import pin
from ..netsearch import inventory as inv
from ..stockaudit import catalog, compute
from ..stockplan import study as old
from ..transferlab.contract import need
from . import client


def policy(folder, prices):
    return dict(
        plan=digest((folder / "PLAN.md").read_bytes()),
        source={
            m.__name__: digest(Path(m.__file__).read_bytes()) for m in (client, client.client, old)
        },
        prices=pin([[list(k), list(v)] for k, v in sorted(prices.items())]),
        methods=list(client.ARMS),
        preference=client.PREFERENCE,
        measurements=inv.BUDGET,
    )


def costmap(geometry):
    rows = geometry["changes"]
    return {tuple(row["topology"]): (row["mm"], row["vias"]) for row in rows}


def rank(arm, costs):
    seq = tuple(catalog.BY_CHOICE[q] for q in client.choices(catalog.FILL, arm, costs))
    need(sorted(seq) == list(range(len(catalog.CHOICES))), "ranking")
    return seq


def results(table, readings, prices):
    grades = inv.lookup(table)
    stock = inv.feasible(table)
    mm = np.asarray([round(prices[q[0]][0] * 1e6) for q in catalog.CHOICES], dtype=np.int64)
    vias = np.asarray([prices[q[0]][1] for q in catalog.CHOICES], dtype=np.int64)
    model = client.client.model_of(catalog.FILL)
    potential = np.zeros(inv.SIZE, dtype=bool)
    expected = []
    actual = []
    for top, d in catalog.CHOICES:
        expected.append(client.client.project(model, top, d)[0])
        actual.append(min(grades[top, d][:7]))
        if min(grades[top, d]) >= 0 and actual[-1] >= client.PREFERENCE:
            potential[compute.blocks()[d]] = True
    stats = {}
    rows = {}
    for arm in client.ARMS:
        sequence = rank(arm, prices)
        rows[arm] = data = compute.project(readings, sequence, stock, grades)
        passed = data[:, 3] == 0
        idx = data[passed, 0]
        goal = np.asarray(actual)[idx] >= client.PREFERENCE
        model_goal = np.asarray(expected)[idx] >= client.PREFERENCE
        stats[arm] = dict(
            summary=compute.metrics(data, stock, grades),
            rank=pin(sequence),
            via_changes=int(vias[idx].sum()),
            centerline_mm=round(float(mm[idx].sum() / 1e6), 6),
            mean_mm=round(float(mm[idx].mean() / 1e6), 6),
            mean_vias=round(float(vias[idx].mean()), 6),
            below=int(np.sum(~goal)),
            predicted_only=int(np.sum(~goal & model_goal)),
            reachable_but_below=int(np.sum(~goal & potential[passed])),
            best_below=int(np.sum(~potential[passed])),
        )
    pairs = {}
    cases = [34794, 15965]
    for a, b in (
        ("minimal", "length"),
        ("length", "holes"),
        ("length", "headroom"),
        ("forecast", "headroom"),
    ):
        valid = (rows[a][:, 3] == 0) & (rows[b][:, 3] == 0)
        x, y = rows[a][:, 0], rows[b][:, 0]
        saved = np.where(valid, mm[x] - mm[y], 0)
        less = np.where(valid, vias[x] - vias[y], 0)
        pairs[a + "/" + b] = dict(
            **old.control(rows[a], rows[b], grades),
            reduced_mm=int((saved > 0).sum()),
            increased_mm=int((saved < 0).sum()),
            reduced_vias=int((less > 0).sum()),
            increased_vias=int((less < 0).sum()),
        )
        if a == "minimal":
            cases.append(int(np.argmax(np.where(valid, saved, -np.inf))))
        if b == "holes":
            cases.append(int(np.argmax(np.where(valid, less, -np.inf))))
    return dict(
        stats=stats,
        pairs=pairs,
        examples=list(dict.fromkeys(cases)),
        reachable=int(potential.sum()),
    ), rows
