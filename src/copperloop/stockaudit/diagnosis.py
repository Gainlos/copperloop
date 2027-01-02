"""Expose the endpoint support and all distinct failure witnesses."""

from collections import Counter

import numpy as np

from ..docking.contract import pin
from ..netsearch import inventory as inv
from ..transferlab.contract import need
from . import catalog, compute


def coverage(points):
    need(points and all(len(x) == 9 for x in points), "points")
    return dict(
        high_counts=[sum(x[j] > 0 for x in points) for j in range(9)],
        equal_axes=[
            [i, j] for i in range(9) for j in range(i + 1, 9) if all(x[i] == x[j] for x in points)
        ],
        supplies=dict(Counter(f"{x[-2]}/{x[-1]}" for x in points)),
    )


def corners(top, parts):
    cases = []
    for label, grid, (a, b) in zip(
        inv.f.LABELS, inv.nodes.quantities(parts, top), inv.nodes.RANGES, strict=True
    ):
        test = grid[:, :, a:b].min(axis=2)
        counts = (np.rint(1e6 * test) < 0).sum(axis=1)
        if sum(counts):
            cases.append(
                dict(
                    label=label,
                    min_value=round(float(test.min()), 6),
                    by_supply=counts.tolist(),
                    corners=int(sum(counts)),
                )
            )
    return cases


def risks(profiles, table, data):
    grades = inv.lookup(table)
    output = {}
    for arm in catalog.ARMS:
        codes, _, _, status, _ = data[arm].T
        exposed = [
            k
            for k, (_, passes, _) in enumerate(profiles[arm])
            if passes and min(grades[catalog.CHOICES[k]]) < 0
        ]
        cases = {}
        for k in sorted(set(map(int, codes[status == 1]))):
            need(k in exposed, "hidden")
            top, d = catalog.CHOICES[k]
            ids = list(map(int, np.flatnonzero(codes == k)))
            trace = {}
            for name in catalog.ARMS:
                ok, events = catalog.probes((top, d), name)
                need(profiles[name][k] == [len(events), ok, pin(events)], "screen")
                trace[name] = dict(
                    passed=ok,
                    cost=len(events),
                    minima=[min(v) for v in zip(*(x[3] for x in events), strict=True)],
                )
            cases[str(k)] = dict(
                topology=list(top),
                design=list(d),
                ids=ids,
                failures=corners(top, d),
                observed=trace,
            )
        output[arm] = dict(vulnerable=len(exposed), chosen=cases)
    return dict(
        prefix=coverage(catalog.participant.tests.pairs(9)[:8]),
        results=output,
        fields=list(compute.FIELDS),
    )
