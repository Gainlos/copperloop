"""Factored endpoint arithmetic for a passive voltage-window detector."""

from functools import lru_cache
from itertools import product

from . import fixture as f


def extremes(v):
    return (v * 0.99, v * 1.01)


@lru_cache(maxsize=8)
def reference(top):
    v, p = [], []
    for rail, t, b in product(f.RAIL, extremes(top), extremes(6040)):
        i = rail / (t + b)
        v.append(i * b)
        p.append(max(t, b) * i * i)
    return min(v), max(v), max(p)


@lru_cache(maxsize=8)
def signal(pull):
    lower, upper = {}, {}
    fault, power, common = 0, 0, 100
    for label, ohms, external in f.CONTACTS:
        samples = []
        for rail, r, t, b in product(f.SUPPLY, extremes(pull), extremes(11500), extremes(11500)):
            if ohms is None:
                output = rail * (t + b) / (r + t + b)
                contact = 0
            else:
                # Series load on the Thevenin equivalent at the connector.
                unloaded = rail * (t + b) / (r + t + b)
                z = r * (t + b) / (r + t + b)
                contact = (unloaded - external) / (z + ohms)
                output = external + contact * ohms
            sense = output * b / (t + b)
            samples.append(sense)
            common = min(common, rail - 2 - sense)
            power = max(
                power, (rail - output) ** 2 / r, (output - sense) ** 2 / t, sense * sense / b
            )
            if not label.startswith(("pressed", "released")):
                fault = max(fault, abs(contact))
        lower[label] = min(samples)
        upper[label] = max(samples)
    return lower, upper, fault, power, common


def measure(design):
    pull, a, b = design
    f.values(design)
    low, high = reference(a), reference(b)
    mn, mx, current, power, common = signal(pull)
    margins = (
        mn["pressed_min"] - low[1],
        high[0] - mx["pressed_max"],
        mn["released_min"] - high[1],
        mn["open"] - high[1],
        low[0] - mx["short"],
        low[0] - mx["bridge"],
        mn["injected"] - high[1],
    )
    return [round((v - f.GUARD) * 1000, 6) for v in margins] + [
        round(5000 - current * 1e6, 6),
        round(1000 * min(common, min(f.SUPPLY) - 2 - max(low[1], high[1])), 6),
        round(100 - 1000 * max(power, low[2], high[2]), 6),
    ]


def failed(reserves):
    return [name for name, v in zip(f.LABELS, reserves, strict=True) if v < 0]
