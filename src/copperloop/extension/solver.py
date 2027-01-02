"""Small public participant: one RC pole, inline probe and vertical PWM escape.

Only the input board and public schema are queried. Analytic estimates and the
occupancy mask are planning heuristics. Neither replaces a native measurement.
"""

import math
from itertools import product

import numpy as np
from sexpdata import loads
from shapely import LineString, Point, box, union_all

from ..board import child, children, polygon
from . import schema

_VOLTAGE = 3.3
_HZ = 20_000
_DRIVER = (0, 100)
_LOAD = (1e6, 10e6)
_PROCESS = ((0.99, 0.8), (1.01, 1.2))
_CORNERS = (*product(_DRIVER, _LOAD, _PROCESS), (100, 1e6, (1, 1)))
# Public fixture: the old CTRL divider, shunt capacitor and downstream load.
_FEED = 10_000
_LOWER = 1 / (1 / 2490 + 1 / 1e6)
_CTRL_CAP = 4.7e-6
_GAIN_MIN = 0.82
_RIPPLE = 0.012
_SETTLE = 0.022
_SHORT = 0.00012
_WIDTH = 0.25
_CLEARANCE = 0.25


def _si(label):
    return float(label[:-1]) * {"k": 1e3, "M": 1e6, "n": 1e-9, "u": 1e-6}[label[-1]]


def _domain(r):
    """Necessary C bounds from ideal-driver corners and DC checks for every corner."""
    low, high, peak = 0.0, math.inf, 0.0
    for source, load, (rm, cm) in _CORNERS:
        resistance = r * rm
        ctrl = _FEED + _LOWER
        bus = 1 / (1 + source * (1 / ctrl + 1 / (resistance + load)))
        short_bus = 1 / (1 + source * (1 / ctrl + 1 / resistance))
        peak = max(peak, _VOLTAGE * short_bus / resistance)
        gain = bus * load / (resistance + load)
        if (
            peak > _SHORT
            or gain < _GAIN_MIN
            or not 0.19 <= short_bus * _LOWER / ctrl <= bus * _LOWER / ctrl <= 0.205
        ):
            return None
        if not source:
            # At Rs=0 the branches decouple. Peak-to-peak = Vdc*tanh(T/(4*tau)).
            scale = cm / (1 / resistance + 1 / load)
            low = max(low, 1 / (4 * _HZ * math.atanh(_RIPPLE / (_VOLTAGE * gain)) * scale))
            high = min(high, _SETTLE / (math.log(20) * scale))
    return low, high, peak


def _estimate(r, c, source, load, process):
    """Eliminate the shared PWM node and solve the two coupled linear RC modes."""
    rm, cm = process
    feed = np.array([1 / _FEED, 1 / (r * rm)])
    factor = 1 / (1 + source * feed.sum())
    conductance = np.diag(feed + [1 / _LOWER, 1 / load])
    conductance -= source * factor * np.outer(feed, feed)
    gain = np.linalg.solve(conductance, feed * factor)
    # In coordinates sqrt(C)*voltage the decay matrix is real symmetric.
    root = np.sqrt([_CTRL_CAP, c * cm])
    rates, vectors = np.linalg.eigh(conductance / np.outer(root, root))
    modes = vectors * (vectors.T @ (root * gain)) / root[:, None]
    # The passive step is monotone. Test each node at its own deadline.
    remaining = (modes * np.exp(-np.outer([0.035, _SETTLE], rates))).sum(axis=1) / gain
    ripple = _VOLTAGE * (modes @ np.tanh(rates / (4 * _HZ)))
    return np.array([gain, remaining, ripple])


def _choose(stats):
    best = None
    best_cost = math.inf
    for r_label in schema.RESISTORS:
        if not _spend(stats, "resistors"):
            break
        r = _si(r_label)
        domain = _domain(r)
        if domain is None:
            stats["rejected"]["dc_or_fault"] += 1
            continue
        low, high, fault = domain
        for c_label in schema.CAPACITORS:
            c = _si(c_label)
            if not low <= c <= high:
                stats["rejected"]["ideal_driver_bound"] += 1
                continue
            if not _spend(stats, "rc_pairs"):
                return best
            estimates = np.array([_estimate(r, c, *corner) for corner in _CORNERS])
            gain = estimates[:, 0, 1].min()
            remaining = estimates[:, 1].max(axis=0)
            ripple = estimates[:, 2].max(axis=0)
            if remaining[0] > 0.05 or ripple[0] > 0.0013:
                stats["rejected"]["ctrl_dynamics"] += 1
                continue
            # Minimise the worst fraction of the four MON allowances consumed.
            cost = float(
                max(
                    (1 - gain) / (1 - _GAIN_MIN),
                    remaining[1] / 0.05,
                    ripple[1] / _RIPPLE,
                    fault / _SHORT,
                )
            )
            if cost > 1:
                stats["rejected"]["monitor_limits"] += 1
                continue
            stats["feasible_pairs"] += 1
            if cost < best_cost:
                best_cost = cost
                best = dict(
                    resistor=r_label,
                    capacitor=c_label,
                    cost=round(cost, 9),
                    ideal_driver_capacitance_nf=[round(v * 1e9, 6) for v in (low, high)],
                    min_monitor_gain=round(float(gain), 9),
                    max_fault_ma=round(fault * 1000, 9),
                    max_ripple_mv_ctrl_mon=(ripple * 1000).round(9).tolist(),
                    max_deadline_residual_ctrl_mon=remaining.round(9).tolist(),
                )
    return best


def _value(node, key):
    rows = children(node, key)
    return rows[0][1] if rows else None


def _point(fp, item):
    x, y, *rotation = child(fp, "at")[1:]
    a = math.radians(rotation[0] if rotation else 0)
    dx, dy = child(item, "at")[1:3]
    return x + dx * math.cos(a) + dy * math.sin(a), y + dy * math.cos(a) - dx * math.sin(a)


def _map(board):
    """Conservative occupied regions for this front-side SMD board family."""
    # A pre-existing filled GND polygon acts as a search mask. The capacitor's
    # return needs a fresh connection after the caller refills the modified board.
    ground = union_all(
        [
            polygon(fill)
            for zone in children(board, "zone")
            if _value(zone, "net") == schema.GROUND
            for fill in children(zone, "filled_polygon")
            if _value(fill, "layer") == "F.Cu"
        ]
    )
    signal, copper, bodies = [], [], []
    offsets = {}
    for fp in children(board, "footprint"):
        pads = children(fp, "pad")
        if fp[1] in (schema.footprint("R101"), schema.footprint("C101")):
            offsets[fp[1]] = {p[1]: child(p, "at")[1] for p in pads}
        points = []
        for pad in pads:
            x, y = _point(fp, pad)
            radius = math.hypot(*child(pad, "size")[1:]) / 2
            points.extend([(x - radius, y - radius), (x + radius, y + radius)])
            if _value(pad, "net") != schema.INPUT:
                copper.append(Point(x, y).buffer(radius))
        if points:
            xs, ys = zip(*points, strict=True)
            bodies.append(box(min(xs), min(ys), max(xs), max(ys)).buffer(0.4))
        for label in children(fp, "property"):
            if _value(label, "layer") == "F.SilkS" and not children(label, "hide"):
                x, y = _point(fp, label)
                a = child(label, "at")[3:]
                w, h = 0.5 * len(label[2]), 0.6
                if a and a[0] % 180:
                    w, h = h, w
                bodies.append(box(x - w, y - h, x + w, y + h))
    for text in children(board, "gr_text"):
        if _value(text, "layer") == "F.SilkS":
            x, y = child(text, "at")[1:3]
            w = 0.6 * len(text[1])
            bodies.append(box(x - w, y - 1, x + w, y + 1))
    for track in children(board, "segment"):
        if _value(track, "layer") != "F.Cu":
            continue
        line = LineString([child(track, end)[1:] for end in ("start", "end")])
        if _value(track, "net") == schema.INPUT:
            signal.append(line)
        else:
            copper.append(line.buffer(_value(track, "width") / 2))
    for via in children(board, "via"):
        copper.append(Point(child(via, "at")[1:3]).buffer(_value(via, "size") / 2))
    return ground, signal, union_all(copper), union_all(bodies), offsets


def _design(choice, tap, y, direction, offsets):
    # Reserve enough pitch for the five-character TP reference on front silk.
    pitch = 4.5
    r = offsets[schema.footprint("R101")]
    c = offsets[schema.footprint("C101")]
    rx = round(tap[0] - direction * r["1"], 6)
    tx = round(rx + direction * pitch, 6)
    cx = round(tx + direction * pitch, 6)
    angle = 0 if direction > 0 else 180
    parts = [
        dict(
            ref="R101",
            value=choice["resistor"],
            nets=[schema.INPUT, schema.MON],
            x=rx,
            y=y,
            angle=angle,
        ),
        dict(ref="TP101", value="MON", nets=[schema.MON], x=tx, y=y, angle=0),
        dict(
            ref="C101",
            value=choice["capacitor"],
            nets=[schema.MON, schema.GROUND],
            x=cx,
            y=y,
            angle=angle,
        ),
    ]
    monitor = [
        [round(rx + direction * r["2"], 6), y],
        [tx, y],
        [round(cx + direction * c["1"], 6), y],
    ]
    tracks = [
        dict(net=schema.INPUT, layer="F.Cu", width=_WIDTH, points=[list(tap), [tap[0], y]]),
        dict(net=schema.MON, layer="F.Cu", width=_WIDTH, points=monitor),
    ]
    # Conservative envelope for the three courtyards and the front references.
    area = box(min(rx, cx) - 2.1, y - 1.4, max(rx, cx) + 2.1, y + 2.9)
    return dict(parts=parts, tracks=tracks), area


def _spend(stats, kind):
    if stats["used"] >= stats["budget"]:
        return False
    stats["used"] += 1
    stats[kind] += 1
    return True


def solve(original_pcb: bytes, budget: int = 256) -> dict:
    """Charge one unit per R domain, nine-corner RC evaluation or complete layout trial."""
    if type(budget) is not int or budget < 0:
        raise ValueError("invalid_budget")
    stats = dict(
        budget=budget,
        used=0,
        resistors=0,
        rc_pairs=0,
        feasible_pairs=0,
        layout_trials=0,
        corners=len(_CORNERS),
        rejected=dict.fromkeys(
            (
                "dc_or_fault",
                "ideal_driver_bound",
                "ctrl_dynamics",
                "monitor_limits",
                "ground_mask",
                "occupied_row",
                "blocked_escape",
                "schema",
            ),
            0,
        ),
        status="budget_exhausted",
    )
    result = dict(design=None, stats=stats)
    choice = _choose(stats)
    if stats["used"] == budget:
        return result
    if not choice:
        stats["status"] = "no_rc_pair"
        return result
    stats["estimates"] = choice
    ground, signal, copper, bodies, offsets = _map(loads(original_pcb.decode()))
    taps = sorted({xy for line in signal for xy in line.coords})
    stats["pwm_taps"] = len(taps)
    if not taps or ground.is_empty or len(offsets) != 2:
        stats["status"] = "missing_geometry"
        return result
    old = union_all(signal)
    # Explore the shortest vertical escapes first, then both row directions.
    # A half-millimetre grid starts beyond the new courtyard and track clearance.
    for step in range(4, int(2 * schema.MAX_LENGTH) + 1):
        for tap, sign, direction in product(taps, (-1, 1), (-1, 1)):
            if not _spend(stats, "layout_trials"):
                return result
            y = round(tap[1] + sign * step / 2, 6)
            design, area = _design(choice, tap, y, direction, offsets)
            if not ground.covers(area):
                stats["rejected"]["ground_mask"] += 1
                continue
            if area.intersects(bodies) or area.intersects(copper) or area.intersects(old):
                stats["rejected"]["occupied_row"] += 1
                continue
            lead = LineString(design["tracks"][0]["points"])
            if lead.intersection(old).length or lead.distance(copper) < _CLEARANCE + _WIDTH / 2:
                stats["rejected"]["blocked_escape"] += 1
                continue
            try:
                wire = schema.validate(**design)
            except ValueError:
                stats["rejected"]["schema"] += 1
                continue
            stats.update(
                status="proposed",
                tap_mm=list(tap),
                row_bounds_mm=[round(v, 6) for v in area.bounds],
                wire=wire,
            )
            result["design"] = design
            return result
    stats["status"] = "no_free_row"
    return result
