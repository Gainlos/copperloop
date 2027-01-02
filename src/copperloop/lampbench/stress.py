"""Post-hoc sensitivity to relay overrun on the narrowest static gate."""

from itertools import product

import numpy as np

from ..lightlab import readback
from ..transferlab.contract import need
from . import judge

LAGS = (0, 50, 100, 200)


def envelope(rail, string, shunt, current, scaled, up_ns, down_ns):
    half = 0.20 * current if scaled else 0.02 / shunt
    rise = rail - string + 0.4
    fall = string
    r = 4.50 + shunt
    s = 4.29 + shunt
    # For the extra on-time after a high trip and extra off-time after a
    # low trip, integrate each autonomous phase exactly. Times use µs.
    b = current + half
    a = current - half
    high = b + (rise / r - b) * (-np.expm1(-r * up_ns / 330000))
    low = a + (a + fall / s) * np.expm1(-s * down_ns / 330000)
    need(np.all(rise > r * high), "headroom")
    active = low > 0
    diff = high - low
    ton = 330 / r * np.log1p(r * diff / (rise - r * high))
    toff = 330 / s * np.log1p(s * diff / (fall + s * low))
    q = (rise * ton - 330 * diff) / r + (330 * diff - fall * toff) / s
    return np.where(active, 1000 * q / (ton + toff), np.nan)


def audit(graph):
    signs = readback.corners()
    measured = readback.solve(graph, 25, False, signs)
    shunt = readback.SENSE[graph["R10"]["mpn"]] * (1 + 0.01 * signs[1])
    all_rows = []
    for scaled in (False, True):
        for lamp, rail in product((6, 8), (11.4, 12.0, 12.6)):
            for up, down in product(LAGS, repeat=2):
                values = envelope(rail, lamp, shunt, measured["current"] * 0.001, scaled, up, down)
                finite = np.isfinite(values)
                need(any(finite), "outside continuous conduction")
                lo = int(np.nanargmin(values))
                hi = int(np.nanargmax(values))
                all_rows.append(
                    dict(
                        scaled=scaled,
                        string=lamp,
                        rail=rail,
                        on=up,
                        off=down,
                        below=int((values < 45).sum()),
                        above=int((values > 55).sum()),
                        unsupported=int((~finite).sum()),
                        min=judge.n(values[lo]),
                        max=judge.n(values[hi]),
                        witness=[lo, hi],
                    )
                )
    return all_rows


def summarize(rows):
    groups = {}
    for scaled in (False, True):
        for label in ("ideal", "matched", "independent"):
            part = [
                r
                for r in rows
                if r["scaled"] == scaled
                and (
                    label == "ideal"
                    and r["on"] == r["off"] == 0
                    or label == "matched"
                    and r["on"] == r["off"] != 0
                    or label == "independent"
                    and r["on"] != r["off"]
                )
            ]
            groups[("scaled_" if scaled else "fixed_") + label] = dict(
                rows=len(part),
                violating=sum(int(r["below"] + r["above"] > 0) for r in part),
                unsupported=sum(r["unsupported"] for r in part),
                min=min(part, key=lambda r: r["min"]),
                max=max(part, key=lambda r: r["max"]),
            )
    return groups
