"""Full endpoint reference, instrument measurements, and paired self-tests."""

import gzip
import json
from functools import partial
from itertools import product

import numpy as np

from ..blind.workorder import digest
from ..leverlab import check
from ..leverlab import fixture as lever
from ..servicebench import policy as hub
from ..servicebench import referee
from ..transferlab.contract import need
from . import meter
from . import participant as client

ORIGIN = (0,) * 9
CORNERS = list(product((-1, 1), repeat=9))
LABELS = dict(lever=lever.LABELS, hub=hub.LIMITS)
COSTS = (0, 4, 8, 12, 16)
ORDER = [[(CORNERS.index(x)) for x in client.sample(9, 71670 + n)] for n in range(64)]


def population():
    for i, design in enumerate(product(lever.FEED, lever.DIVIDER, lever.DIVIDER)):
        yield ("lever", f"L{i:03}", design)
    for k in hub.SELECTED:
        for i, design in enumerate(hub.options(2)):
            yield ("hub", f"{k}.{i:03}", design)


def adapters(case):
    family, name, parts = case
    if family == "lever":
        return partial(meter.lever, parts), check.compute(parts)[0]
    settings = hub.conditions(hub.SELECTED[name.split(".")[0]])
    return partial(meter.hub, settings, parts), referee.scalar(settings, parts)


def first(rows):
    return [
        next((i for i, v in enumerate(column) if v < 0), None) for column in zip(*rows, strict=True)
    ]


def run_client(read, arm):
    nominal = read(ORIGIN)
    history = []

    def observe(point):
        need(point != ORIGIN and point not in [p for p, _ in history], "point")
        values = read(point)
        history.append((point, values))
        return values

    issues = client.plan(arm, 9, nominal, observe)
    need(len(history) == client.BUDGET, "budget")
    hits = first([nominal] + [v for _, v in history])
    need([i for i, x in enumerate(hits) if x is not None] == issues, "reported")
    return dict(points=[p for p, _ in history], first=hits)


def trace(case, read):
    saved = {}

    def instrument(x):
        if x not in saved:
            saved[x] = read(x)
        return saved[x]

    trials = {arm: run_client(instrument, arm) for arm in client.ARMS}
    return dict(case=case, trials=trials, samples=[[x, saved[x]] for x in sorted(saved)])


def evaluate(case):
    read, expected = adapters(case)
    log = trace(case, read)
    endpoints = np.asarray([read(c) for c in CORNERS])
    truth = endpoints.min(axis=0)
    need(np.array_equal(truth, expected), "oracle")
    chosen = endpoints[np.asarray(ORDER)]
    nominal = np.array(read(ORIGIN))
    mask = nominal < 0
    first_index = np.where(
        mask, 0, np.where((chosen < 0).any(axis=1), np.argmax(chosen < 0, axis=1) + 1, 17)
    )
    signed = np.rint(endpoints * 1e6).astype("<i8")
    return dict(
        **log,
        expected=expected,
        worst=endpoints.argmin(axis=0).tolist(),
        raw=digest(signed.tobytes()),
        draws=first_index.tolist(),
    )


def line(record):
    return (
        json.dumps(record, allow_nan=False, sort_keys=True, separators=(",", ":")).encode() + b"\n"
    )


def payload(path, reverse=False):
    jobs = list(population())
    result = {}
    for j, case in enumerate(reversed(jobs) if reverse else jobs, 1):
        result[case[1]] = line(evaluate(case))
        if not j % 1000:
            print(j, flush=True)
    with (
        path.open("xb") as f,
        gzip.GzipFile(filename="", mode="wb", fileobj=f, mtime=0, compresslevel=6) as z,
    ):
        for _, key, _ in jobs:
            z.write(result[key])
    return digest(path.read_bytes())
