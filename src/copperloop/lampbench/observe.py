"""Recover whole cycles by rising inductor conduction, not fixed sampling times."""

import gzip

import numpy as np

from ..blind.workorder import digest
from ..transferlab.contract import need
from . import deck


def trace(raw, step):
    header, body = raw.split(b"\n", 1)
    need(header.decode().split() == list(deck.COLS), "columns")
    values = np.fromstring(body, sep=" ").reshape((-1, len(deck.COLS)))
    t = values[:, 0]
    need(
        len(t) == len(body.splitlines()) and len(t) > 1000 and np.isfinite(values).all(),
        "truncated",
    )
    delta = np.diff(t)
    need(
        0 < t[0] < 1e-8
        and delta.min() > 0
        and delta.max() <= step * 1.001e-9
        and abs(t[-1] * 1e6 - deck.DT * len(deck.EVENTS)) < 1e-5,
        "time",
    )
    return values.T


def capture(raw, args):
    _, supply, _, _, _, step = args
    t, coil, switch, lever, ctrl, contact, terminal = trace(raw, step)
    t = t * 1e6
    i = coil * 1000
    area = np.r_[0.0, np.cumsum((i[1:] + i[:-1]) * 0.5 * np.diff(t))]
    onset = np.flatnonzero((switch[1:] < supply / 2) & (switch[:-1] >= supply / 2)) + 1
    phases = []
    for k, (label, *_) in enumerate(deck.EVENTS):
        zero = deck.DT * k
        pick = onset[(t[onset] > zero + 0.1) & (t[onset] < zero + deck.DT)]
        need(len(pick) >= 6, "no complete cycles")
        stable = slice(
            np.searchsorted(t, zero + 0.5 * deck.DT), np.searchsorted(t, zero + deck.DT - 0.1)
        )

        def bounds(vec, stable=stable):
            return [round(float(f(vec[stable])), 8) for f in (min, max)]

        cycles = []
        for a, b in zip(pick[:-1], pick[1:], strict=True):
            window = i[a : b + 1]
            mean = (area[b] - area[a]) / (t[b] - t[a])
            cycles.append(
                [
                    round(float(x), 6)
                    for x in (t[a] - zero, t[b] - zero, mean, window.min(), window.max())
                ]
            )
        phases.append(
            dict(
                label=label,
                cycles=cycles,
                brake=bounds(lever),
                ctrl=bounds(ctrl),
                contact_ma=bounds(contact * 1000),
                voltage=bounds(terminal),
                current_ma=bounds(i),
            )
        )
    return dict(hash=digest(raw), samples=len(t), phases=phases)


def measure(folder, graphs):
    outputs = []
    for i, args in enumerate(deck.sweep()):
        raw = gzip.decompress((folder / f"{i:02d}.tsv.gz").read_bytes())
        outputs.append(
            dict(args=args, deck=digest(deck.netlist(graphs[args[0]], args)), **capture(raw, args))
        )
    return outputs
