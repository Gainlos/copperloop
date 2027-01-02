"""Self-contained deterministic MCP client. No access to the grading package."""

import math
from itertools import combinations, product


def generate(job):
    old = job["fitted"]
    for count in range(1, job["max_edits"] + 1):
        for group in combinations(sorted(old), count):
            for row in product(sorted(job["inventory"]), repeat=count):
                if all(old[k] != n for k, n in zip(group, row, strict=True)):
                    yield dict(zip(group, row, strict=True))


def predict(job, parts, full):
    net = job["network"]
    c = job["conditions"]
    lim = job["limits"]
    nominal = job["fitted"] | parts
    tol = c["tolerance_pct"] / 100
    adjustments = [1 - tol, 1 + tol] if full else [1]
    voltages = c["reference_mv"] if full else [c["nominal_mv"]]

    def divider(side):
        rt, rb = [nominal[key] for key in net[side]]
        volts = []
        currents = []
        for v, f, g in product(voltages, adjustments, adjustments):
            u = v / (rt * f + rb * g)
            volts.append(u * rb * g)
            currents.append(u * 1000)
        return min(volts), max(volts), max(currents)

    low, high = divider("low"), divider("high")
    vmin, vmax = c["rail_mv"]
    cap = (c["cap_nf"] + lim["extra_nf"]) / 1000
    rows = []
    for p, q, r, s in product(adjustments, repeat=4):
        f = nominal[net["feed"]] * p
        d = nominal[net["discharge"]] * q
        signal = net["signal"][0] * r + net["signal"][1] * s
        fraction = net["signal"][1] * s / signal
        y = 1 + d / f + d / signal
        tau = cap * d / y
        rest = vmax * d / (f * y)
        peak = rest + (vmax - rest) * math.exp(-lim["shed_us"] / tau)
        far = max(0, vmin / f - lim["leak_ua"] / 1000) * d / y
        progress = far * (-math.expm1(-lim["recovery_us"] / tau))
        ground = vmax * d / f / (y + d / c["short_ohm"])
        m = lim["guard_mv"]
        rows.append(
            dict(
                shed=c["off_mv"] - peak,
                recover=progress * fraction - low[1] - m,
                ceiling=high[0] - rest * fraction - m,
                short=low[0] - ground * fraction - m,
                active=vmin * fraction - high[1] - m,
                feed=lim["feed_ua"] - vmax * 1000 / f,
                bleed=lim["bleed_ua"] - vmax * 1000 / d,
                reference=c["reference_ua"] - max(low[2], high[2]),
            )
        )
    return {k: round(min(t[k] for t in rows), 6) for k in job["measures"]}


def blocked(job, rows):
    failures = {frozenset(k for k, n in row.items() if n < 0) for row in rows}
    for size in range(1, len(job["measures"]) + 1):
        for group in combinations(job["measures"], size):
            if all(f.intersection(group) for f in failures):
                return list(group)
    raise ValueError("expected conflict")


def act(ask, arm):
    job = ask("brief", {})
    if arm == "keep":
        return ask("deliver", {"parts": {}})
    if arm == "fixed":
        return ask("deliver", {"parts": {job["network"]["low"][1]: 2490}})
    start = ask("measure", {})["margins"]
    if min(start.values()) >= 0:
        return ask("deliver", {"parts": {}})
    space = [(x, predict(job, x, arm == "corners")) for x in generate(job)]
    offsets = {k: 0 for k in start}
    seen = {}
    for _ in range(job["max_previews"]):
        rows = [start]
        for i, (_, nom) in enumerate(space):
            estimate = seen.get(i) or {k: round(n + offsets[k], 6) for k, n in nom.items()}
            if min(estimate.values()) >= 0:
                break
            rows.append(estimate)
        else:
            return ask("escalate", {"review": blocked(job, rows)})
        parts = space[i][0]
        if arm != "feedback":
            return ask("deliver", {"parts": parts})
        observed = ask("preview", {"parts": parts})["margins"]
        seen[i] = observed
        if min(observed.values()) >= 0:
            return ask("deliver", {"parts": parts})
        offsets = {k: observed[k] - nom[k] for k in observed}
    # Exhausted preview budget. Do not assert infeasibility without a conflict.
    return ask("deliver", {"parts": parts})
