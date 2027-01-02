"""P01 participant self-test from the exported requirements.

Integrate the four-node RC equations by trapezoidal steps. On each constant
segment, jump any number of steps using the homogeneous transition matrix.
No access to SPICE, the reference sweep, grading records or any solution.
"""

from collections import Counter
from itertools import product

import numpy as np

REFS = ("R1", "R2", "R3", "C1", "C2", "C3")
NODES = {"VIN": 0, "A": 1, "OUT": 2, "B": 3}
SIGNALS = {"vout": 2, "vaux": 3, "isupply": 0}


def buy(req, bom):
    inventory = req["catalogue"]
    demand = Counter([*bom.values(), "J3"])
    cents = sum(n * inventory[key]["cents"] for key, n in demand.items())
    short = {
        key: n * req["lot"] - inventory[key]["stock"]
        for key, n in demand.items()
        if n * req["lot"] > inventory[key]["stock"]
    }
    return {"cents": cents, "shortage": short, "affordable": cents <= req["max_cents"]}


def values(req, options, full):
    nominal = np.array([[req["catalogue"][row[k]]["value_si"] for k in REFS] for row in options])
    axes = [(0,) * 6]
    if full:
        axes.extend(product((-1, 1), repeat=6))
    tol = np.array([req["tolerances"][k] for k in REFS])
    return (nominal[:, None, :] * (1 + np.array(axes) * tol)).reshape(-1, 6)


def trajectory(source, tap, parts, scene, *, steps):
    n = len(parts)
    g = np.zeros((n, 4, 4))
    g[:, 0, 0] = 1 / source
    g[:, 2, 2] = 1 / scene["sensor_ohm"]
    g[:, 3, 3] = 1 / scene["aux_ohm"]
    for index, (a, b) in enumerate(((0, 1), (1, 2), (NODES[tap], 3))):
        y = 1 / parts[:, index]
        g[:, a, a] += y
        g[:, b, b] += y
        g[:, a, b] -= y
        g[:, b, a] -= y
    initial = np.array([scene["start"] / source, 0, 0, 0])
    load = np.array([scene["level"] / source, 0, -scene["sensor_a"], -scene["aux_a"]])
    dc = np.linalg.inv(g)
    rest = (dc @ initial)[..., None]
    driven = (dc @ load)[..., None]
    width = scene["width_us"]
    if np.array_equal(initial, load):
        for c in scene["checks"]:
            yield c, rest[:, SIGNALS[c["signal"]], 0]
        return
    cdt = np.zeros_like(g)
    for i in range(1, 4):
        cdt[:, i, i] = 2e6 * steps * parts[:, i + 2]
    inverse = np.linalg.inv(cdt + g)
    transition = inverse @ (cdt - g)

    def ramp(start, a, b):
        x = start
        for j in range(steps):
            x = transition @ x + (inverse @ (2 * a + (b - a) * ((2 * j + 1) / steps)))[..., None]
        return x

    state = ramp(rest, initial, load)
    clock = 1
    applied = driven
    cache = {}

    def advance(t):
        if not t:
            return state
        if t not in cache:
            cache[t] = np.linalg.matrix_power(transition, steps * t)
        return applied + cache[t] @ (state - applied)

    for check in sorted(scene["checks"], key=lambda c: c["us"]):
        t = check["us"]
        if clock <= width < t:
            state = ramp(advance(width - clock), load, initial)
            applied = rest
            clock = width + 1
        if t < clock or check["signal"] == "isupply":
            raise ValueError("unsupported public stimulus")
        state = advance(t - clock)
        clock = t
        yield check, state[:, SIGNALS[check["signal"]], 0]


def sweep(req, tap, options, *, full=True, steps=8):
    parts = values(req, options, full)
    for event in req["events"]:
        for check, voltage in trajectory(req["source_ohm"], tap, parts, event, steps=steps):
            result = voltage
            if check["signal"] == "isupply":
                result = (event["start"] - voltage) / req["source_ohm"]
            if not np.isfinite(result).all():
                raise ValueError("nonfinite public estimate")
            yield event["key"], check, result.reshape(len(options), -1)


def margin(check, readings):
    return np.minimum(readings - check["low"], check["high"] - readings) / (
        check["high"] - check["low"]
    )


def check(req, patch, *, steps=8):
    if not patch:
        return dict(status="issues", issues=["missing_output"], requirements=[])
    bom = req["existing"]["bom"] | patch["bom"]
    purchase = buy(req, bom)
    issues = []
    if purchase["shortage"]:
        issues.append("stock")
    if not purchase["affordable"]:
        issues.append("cost")
    records = []
    tap = patch["netlist"]["R3"][0]
    for event, probe, readings in sweep(req, tap, [bom], steps=steps):
        metric = margin(probe, readings[0])
        index = int(metric.argmin())
        key = f"{event}.{probe['signal']}.{probe['us']}us"
        if metric[index] < 0:
            issues.append(key)
        records.append(
            dict(
                id=key,
                low=probe["low"],
                high=probe["high"],
                corners=len(metric),
                outside=int((metric < 0).sum()),
                worst="nominal"
                if not index
                else format(index - 1, "06b").replace("0", "-").replace("1", "+"),
                value=round(float(readings[0, index]), 10),
                margin=round(float(metric[index]), 9),
            )
        )
    return dict(
        status="issues" if issues else "clean",
        issues=issues,
        requirements=records,
        purchase=purchase,
    )


def rank(req, tap, options, *, full):
    score = np.full(len(options), np.inf)
    for _, probe, readings in sweep(req, tap, options, full=full):
        score = np.minimum(score, margin(probe, readings).min(axis=1))
    return [(float(v), opt) for v, opt in zip(score, options, strict=True) if v > 1e-6]


def choose(req):
    """Nominal screen, then all 64 corners. Favor worst normalized margin."""
    options = []
    for r, c in product(req["new_stock"]["R3"], req["new_stock"]["C3"]):
        bom = req["existing"]["bom"] | {"R3": r, "C3": c}
        p = buy(req, bom)
        if p["affordable"] and not p["shortage"]:
            options.append(bom)
    candidates = []
    for tap in req["taps"]:
        viable = [bom for _, bom in rank(req, tap, options, full=False)]
        if viable:
            candidates.extend(
                (v, -buy(req, bom)["cents"], tap, bom["R3"], bom["C3"])
                for v, bom in rank(req, tap, viable, full=True)
            )
    if not candidates:
        raise ValueError("no robust option")
    _, _, tap, r, c = max(candidates)
    return tap, r, c


def route(req, tap, r, c):
    """Use a lower-row footprint template and the nearest existing tap pad."""
    board = req["existing"]
    pad = min(
        (abs(18 - x), x, y)
        for ref, (px, py, direction) in board["place"].items()
        for i, net in enumerate(board["netlist"][ref])
        for x, y in [(px + 6 * i * (direction == "H"), py + 6 * i * (direction == "V"))]
        if net == tap
    )
    _, x, y = pad
    start = [x, y]
    jx, jy, _ = req["ports"]["J3"]
    supply = [start, [x, jy - 2]]
    if x != 18:
        supply.append([18, jy - 2])
    supply.append([18, jy])
    gnd = req["existing"]["place"]["C2"]
    return dict(
        netlist={"R3": [tap, "B"], "C3": ["B", "GND"]},
        bom=dict(R3=r, C3=c),
        place={"R3": [18, jy, "H"], "C3": [32, jy, "V"]},
        tracks=[
            dict(net=tap, layer="B.Cu", points=supply),
            dict(net="B", layer="F.Cu", points=[[24, jy], [32, jy], [jx, jy]]),
            dict(
                net="GND",
                layer="B.Cu",
                points=[[gnd[0], gnd[1] + 6], [gnd[0], jy + 6], [32, jy + 6]],
            ),
            dict(net="GND", layer="F.Cu", points=[[32, jy + 6], [jx, jy + 6]]),
        ],
    )
