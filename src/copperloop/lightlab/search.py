"""Factor the finite grammar by shared shunt and bound the loaded dividers."""

from itertools import product
from math import exp

from . import stock as s


def legs(branch, celsius, side):
    kind, a, b = branch
    # side -1 gives the lowest divider potential. Also include the other
    # two signs when bounding the bias current, which depends on total load.
    x = a * (1 - side * s.tolerance(a))
    y = b * (1 + side * s.tolerance(b)) if b else 0
    direction = -side if kind == "upper" else side
    n = (
        10000
        * (1 + 0.01 * direction)
        * exp(3950 * (1 - 0.03 * direction) * (1 / (273.15 + celsius) - 1 / 298.15))
    )
    if kind == "upper":
        return n, a * (1 + side * s.tolerance(a))
    if kind == "lower":
        return x, n
    if kind == "series":
        return x, y + n
    if kind == "parallel":
        return x, y * n / (y + n)
    return x, y


def control(a, b, ref, leak, ron, rc):
    z = a * b / (a + b)
    v = ref * b / (a + b) + leak * z
    return (rc * v + (ron + z) * 2.5) / (rc + ron + z)


def forecast(branch, temp):
    a, b = legs(branch, temp, 0)
    typical = control(a, b, 3, 0, 5, 50000)
    endpoints = []
    cases = [legs(branch, temp, sign) for sign in (-1, 1)]
    for sign, (a, b) in zip((-1, 1), cases, strict=True):
        for ron, rc in product((1, 20), (40000, 60000)):
            endpoints.append(control(a, b, 3 + sign * 0.072, sign * 1e-6, ron, rc))
    # Separate lower bounds suffice even when the components covary.
    load = 3.072 / (min(x[0] for x in cases) + min(x[1] for x in cases)) + 1e-6 + 3.072 / 40000
    return (typical, min(endpoints), max(endpoints), load)


def examine(branch, tail):
    temps = (25,) if tail else s.TEMPS
    return branch, [forecast(branch, t) for t in temps]


def rates(branch, forecasts, shunt, tail, room_only=False):
    # The ideal dimmer clamps above 2.5 V. Below 0.5 V the linear
    # extrapolation ranks proposals only and cannot pass the validity gate.
    curves = []
    for typ, low, high, _ in forecasts:
        curves.append(
            (
                100 * min(1, typ / 2.5) / shunt,
                95 * min(1, low / 2.5) / (1.01 * shunt),
                105 * min(1, high / 2.5) / (0.99 * shunt),
            )
        )
    aim = 50 if tail else 200
    mid, lo, hi = curves[0]
    error = abs(mid - aim) / aim
    slack = min(lo / aim - 0.9, 1.1 - hi / aim)
    ctrl = min(v[1] for v in forecasts)
    if not tail and not room_only:
        error += abs(curves[-1][0] - 75) / 75
        slack = min(slack, (curves[-1][1] - 50) / 75, (100 - curves[-1][2]) / 75)
        if branch[0] in ("fixed", "upper") or any(
            prev[1] <= later[1] or prev[2] <= later[2]
            for prev, later in zip(curves[:-1], curves[1:], strict=True)
        ):
            slack = min(slack, -1.0)
    return dict(
        branch=branch,
        load=max(row[3] for row in forecasts),
        slack=min(slack, ctrl - 0.5),
        error=error,
        nominal=all(v[0] >= 0.5 for v in forecasts),
    )


MAX_LOAD = (4.75 - 3.072) / (620 * 1.01) - 82e-6


def build():
    tails = [examine(b, True) for b in s.branches("fixed")]
    brakes = [examine(b, False) for kind in s.MODES for b in s.branches(kind)]
    proposals = {}
    stats = []
    finalists = []

    def offer(label, shunt, t, b, score):
        key = (*score, shunt, t["branch"], b["branch"])
        if label not in proposals or key < proposals[label][0]:
            proposals[label] = (
                key,
                dict(
                    shunt=shunt,
                    tail=t["branch"],
                    brake=b["branch"],
                    score=[round(x, 10) for x in score],
                ),
            )

    for shunt in s.SHUNTS:
        tt = [rates(*row, shunt, True) for row in tails]
        bb = [rates(*row, shunt, False) for row in brakes]
        possible = [t for t in tt if t["slack"] >= 0]
        good = {mode: 0 for mode in s.MODES}
        pairs = 0
        for b in bb:
            if b["slack"] < 0:
                continue
            good[b["branch"][0]] += 1
            for t in possible:
                if t["load"] + b["load"] > MAX_LOAD:
                    continue
                pairs += 1
                finalists.append(dict(shunt=shunt, tail=t["branch"], brake=b["branch"]))
                offer(
                    "joint",
                    shunt,
                    t,
                    b,
                    (-min(t["slack"], b["slack"]), t["error"] + b["error"], t["load"] + b["load"]),
                )
        stats.append(dict(shunt=shunt, tail=len(possible), brake=good, pairs=pairs))

        def closest(rows):
            return min((r for r in rows if r["nominal"]), key=lambda x: (x["error"], x["branch"]))

        t = closest(tt)
        fixed = [rates(*row, shunt, False, True) for row in brakes if row[0][0] == "fixed"]
        for label, sub in (("fixed", fixed), ("nominal", bb)):
            b = closest(sub)
            offer(label, shunt, t, b, (t["error"] + b["error"],))
    return dict(
        dividers=[len(tails), len(brakes)],
        combinations=len(s.SHUNTS) * len(tails) * len(brakes),
        counts=stats,
        finalists=finalists,
        selections={k: v for k, (_, v) in proposals.items()},
    )


def supply(selection):
    return s.connect(selection["tail"], selection["brake"], selection["shunt"])
