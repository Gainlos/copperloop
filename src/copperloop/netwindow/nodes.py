"""Stamp every branch of a candidate circuit, including the connector load."""

from functools import lru_cache
from itertools import product

import numpy as np

from ..leverlab import fixture as f
from ..transferlab.contract import need

PORTS = (("V5", "HIGH", "V12"), ("GND", "LOW"), ("V5", "V12"))
TOPOLOGIES = tuple(product(*PORTS))
RATIOS = np.array(list(product((0.99, 1.01), repeat=7))).T[:, None, :, None]
RAILS = {
    "V12": np.array([11.4, 12.6] * 2)[:, None, None],
    "V5": np.array([4.75, 4.75, 5.25, 5.25])[:, None, None],
    "GND": 0.0,
}
RANGES = ((0, 2), (0, 2), (2, 4), (4, 5), (5, 6), (6, 7), (7, 8), (4, 8), (0, 8), (0, 8))
COUNT = 4096


def validate(design, topology):
    need(
        type(design) in (list, tuple) and len(design) == 3 and all(type(v) is int for v in design),
        "parts",
    )
    f.values(design)
    need(type(topology) in (list, tuple) and tuple(topology) in TOPOLOGIES, "topology")


def solve(names, edges, known, shape, short=False):
    n = len(names)
    g = np.zeros((*shape, n, n))
    rhs = np.zeros((*shape, n))
    for a, b, y in edges:
        for u, v in ((a, b), (b, a)):
            if u not in names:
                continue
            i = names.index(u)
            g[..., i, i] += y
            if v in names:
                g[..., i, names.index(v)] -= y
            else:
                rhs[..., i] += known[v] * y
    if short:
        # An ideal short fixes the contact potential. Retain KCL at its neighbours.
        i = names.index("LEVER")
        g[:, :, 5, i, :] = 0
        g[:, :, 5, i, i] = 1
        rhs[:, :, 5, i] = 0
    voltages = np.linalg.solve(g, rhs[..., None])[..., 0]
    return {**known, **{node: voltages[..., i] for i, node in enumerate(names)}}


def peak(edges, nodes):
    return np.maximum.reduce(
        np.broadcast_arrays(*[(nodes[u] - nodes[v]) ** 2 * y for u, v, y in edges])
    )


@lru_cache(maxsize=8)
def input_stage(feed):
    r, s, t = RATIOS[:3] * np.array([feed, 11500, 11500])[:, None, None, None]
    edges = [("V12", "LEVER", 1 / r), ("LEVER", "SENSE", 1 / s), ("SENSE", "GND", 1 / t)]
    load = np.asarray([1 / ohm if ohm else 0.0 for _, ohm, _ in f.CONTACTS])
    known = {**RAILS, "EXT": np.asarray([v for _, _, v in f.CONTACTS])}
    nodes = solve(("LEVER", "SENSE"), [*edges, ("LEVER", "EXT", load)], known, (4, 128, 8), True)
    x, y = nodes["LEVER"], nodes["SENSE"]
    current = (nodes["V12"] - x) / r - (x - y) / s
    return x, y, current, peak(edges, nodes)


@lru_cache(maxsize=128)
def references(r4, r6, source, drain, high):
    a, b, c, d = RATIOS[3:] * np.array([r4, 6040, r6, 6040])[:, None, None, None]
    edges = [
        (source, "LOW", 1 / a),
        ("LOW", "GND", 1 / b),
        (high, "HIGH", 1 / c),
        ("HIGH", drain, 1 / d),
    ]
    v = solve(("LOW", "HIGH"), edges, RAILS, (4, 128, 1))
    return v["LOW"], v["HIGH"], peak(edges, v)


def signals(design, topology):
    validate(design, topology)
    x, y, i, p = input_stage(design[0])
    a, b, q = references(*design[1:], *topology)
    return x, y, a, b, i, np.maximum(p, q)


def raw(design, topology):
    return np.stack(np.broadcast_arrays(*signals(design, topology)[:5]), axis=-1).reshape(
        4, 1024, 5
    )


def quantities(design, topology):
    _, y, a, b, i, p = signals(design, topology)
    common = RAILS["V12"] - 2 - np.maximum(y, np.maximum(a, b))
    return (
        1000 * (y - a) - 15,
        1000 * (b - y) - 15,
        1000 * (y - b) - 15,
        1000 * (y - b) - 15,
        1000 * (a - y) - 15,
        1000 * (a - y) - 15,
        1000 * (y - b) - 15,
        5000 - 1e6 * abs(i),
        1000 * common,
        100 - 1000 * p,
    )


def summarize(design, topology):
    margins = []
    witnesses = []
    for data, (start, end) in zip(quantities(design, topology), RANGES, strict=True):
        view = data[:, :, start:end]
        # Quantize before tie-breaking so last-bit differences cannot move the counterexample.
        scaled = np.rint(1e6 * view)
        row, col = divmod(int(scaled.argmin()), end - start)
        margins.append(int(scaled.min()) / 1e6)
        witnesses.append(row * 8 + start + col)
    return margins, witnesses


def inspect(design, topology, point):
    need(type(point) is int and 0 <= point < COUNT, "point")
    rail, slot = divmod(point, 1024)
    row, contact = divmod(slot, 8)
    name, r, v = f.CONTACTS[contact]
    readings = raw(design, topology)[rail, slot]
    reserves = {
        label: round(float(data[rail, row, contact]), 6)
        for label, (i, j), data in zip(f.LABELS, RANGES, quantities(design, topology), strict=True)
        if i <= contact < j
    }
    return dict(
        point=point,
        contact=name,
        ohms=r,
        external_v=v,
        v12=f.SUPPLY[rail % 2],
        v5=f.RAIL[rail // 2],
        resistors=[round(float(z), 6) for z in RATIOS[:, 0, row, 0] * f.values(design)],
        readings=dict(
            zip(
                ("lever_v", "sense_v", "low_v", "high_v", "connector_a"),
                map(float, readings),
                strict=True,
            )
        ),
        margins=reserves,
    )
