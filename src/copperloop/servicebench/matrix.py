"""Vectorized endpoint grading of a finite stock space. No board generation here."""

from itertools import product

import numpy as np

from . import policy


def outcomes(settings, selection):
    # The two divider loads are independent of the passive port, so their
    # extrema occur at opposite tolerances. Keep all 16 port resistance choices.
    orders = np.asarray(selection, dtype=float)
    pull, bleed, la, lb, ha, hb = orders.T
    low_min = 1223 * lb * 0.99 / (la * 1.01 + lb * 0.99)
    low_max = 1260 * lb * 1.01 / (la * 0.99 + lb * 1.01)
    high_min = 1223 * hb * 0.99 / (ha * 1.01 + hb * 0.99)
    high_max = 1260 * hb * 1.01 / (ha * 0.99 + hb * 1.01)
    ref = np.maximum(1.260e6 / ((la + lb) * 0.99), 1.260e6 / ((ha + hb) * 0.99))
    c = 1.2 + settings["extra_nf"] / 1000
    m = settings["guard_mv"]
    scales = np.asarray(list(product((0.99, 1.01), repeat=4))).T
    feed = pull[:, None] * scales[0]
    load = bleed[:, None] * scales[1]
    top = 10000 * scales[2]
    bottom = 10000 * scales[3]
    gain = bottom / (top + bottom)
    total = 1 / feed + 1 / load + 1 / (top + bottom)
    full = 5250 / feed / total
    tau = c / total
    residual = full + (5250 - full) * np.exp(-settings["shed_us"] / tau)
    rise = (
        np.maximum(4750 / feed - settings["leak_ua"] / 1000, 0)
        / total
        * (-np.expm1(-settings["recovery_us"] / tau))
    )
    held = 5250 / feed / (1 + total)
    values = (
        500 - np.max(residual, axis=1),
        np.min(rise * gain, axis=1) - low_max - m,
        high_min - m - np.max(full * gain, axis=1),
        low_min - m - np.max(held * gain, axis=1),
        np.full_like(ha, np.min(4750 * gain)) - high_max - m,
        settings["feed_ua"] - 5250000 / (pull * 0.99),
        settings["bleed_ua"] - 5250000 / (bleed * 0.99),
        105 - ref,
    )
    return np.round(np.array(values).T, 6)


def survey(settings, budget=2):
    stock = list(policy.options(budget))
    data = outcomes(settings, stock)
    passing = np.flatnonzero((data >= 0).all(axis=1)).tolist()
    index = passing[0] if passing else None
    return dict(
        total=len(stock),
        viable=len(passing),
        edits=None if index is None else len(policy.changes(stock[index])),
        first=None if index is None else policy.changes(stock[index]),
        failures=[k for k, v in zip(policy.LIMITS, data[0], strict=True) if v < 0],
    )
