"""Public K01 design checks on the supplied PCB lands and vendor data.

This estimates an isolated indicator branch. It does not change or simulate the PCB.
"""

import json
import math
import re
from collections import Counter
from hashlib import sha256
from itertools import product
from pathlib import Path

from ..board import child, children, read_board

_AXES = {0: (1, 0), 90: (0, 1), 180: (-1, 0), 270: (0, -1)}
_LOTS = ("L01", "L02", "L03")


def _branch(path, board, core):
    if path.is_symlink() or sha256(path.read_bytes()).hexdigest() != board["board_sha256"]:
        raise ValueError("K01 board mismatch")
    parts = {}
    for fp in children(read_board(path), "footprint"):
        props = {prop[1]: prop[2] for prop in children(fp, "property")}
        ref = props.get("Reference")
        if ref in ("D910", "R910"):
            if ref in parts or child(fp, "layer")[1] != "F.Cu" or len(child(fp, "at")) != 3:
                raise ValueError("unsupported K01 footprint")
            parts[ref] = (props["Value"], children(fp, "pad"))
    if set(parts) != {"D910", "R910"}:
        raise ValueError("missing K01 indicator branch")
    value, resistor = parts["R910"]
    match = re.fullmatch(r"(\d+(?:\.\d+)?)([Rk])", value)
    if not match:
        raise ValueError("unsupported R910 value")
    ohms = float(match[1]) * (1000 if match[2] == "k" else 1)
    _, diode = parts["D910"]
    nets = [child(p, "net")[1] for p in resistor]
    if len(nets) != 2 or nets.count(board["rail"]) != 1 or ohms <= 0:
        raise ValueError("unexpected R910 connection")
    nets.remove(board["rail"])
    lands = {}
    for pad in diode:
        width, height = child(pad, "size")[1:]
        radius = min(width, height) * child(pad, "roundrect_rratio")[1]
        # The farthest square corner must fit inside the rounded copper land.
        d = [max(0, core / 2000 - size / 2 + radius) for size in (width, height)]
        if (
            str(pad[3]) != "roundrect"
            or math.hypot(*d) > radius
            or "F.Cu" not in child(pad, "layers")[1:]
        ):
            raise ValueError("D910 core outside pad")
        lands[child(pad, "net")[1]] = tuple(1000 * v for v in child(pad, "at")[1:])
    if len(diode) != 2 or len(lands) != 2 or set(lands) != {"GND", nets[0]}:
        raise ValueError("unexpected D910 connection")
    return ohms, (lands["GND"], lands[nets[0]])


def _load(kit_dir):
    req = json.loads((kit_dir / "requirements.json").read_bytes())
    if (
        req["task"] != "K01"
        or set(req["boards"]) != set(_LOTS)
        or not set(req["angles"]) <= _AXES.keys()
        or len(req["catalogue"]) > 8
    ):
        raise ValueError("unsupported K01 requirements")
    facts = {}
    for key in _LOTS:
        files = list((kit_dir / key).glob("*.kicad_pcb"))
        if len(files) != 1:
            raise ValueError("expected one PCB per lot")
        facts[key] = _branch(files[0], req["boards"][key], req["land_core_side"])
    return req, facts


def _contact(req, lands, part, angle):
    dx, dy = _AXES[angle]
    half = part["spacing"] * part["cathode_side"] / 2
    dims = (part["contact_length"], part["contact_width"])
    if dy:
        dims = dims[::-1]
    edge = req["land_core_side"] / 2
    error = req["placement_error"]

    def fraction(sign, land):
        # Rectangular overlap decreases with absolute centre offset on each axis.
        area = 1
        for x, axis, width in zip(land, (dx, dy), dims, strict=True):
            gap = abs(sign * half * axis - x) + error
            area *= max(0, min(edge, gap + width / 2) - max(-edge, gap - width / 2))
        return 100 * area / math.prod(dims)

    forward = min(fraction(1, lands[0]), fraction(-1, lands[1]))
    backward = min(fraction(-1, lands[0]), fraction(1, lands[1]))
    return max(forward, backward), forward > backward


def _current(volts, ohms, saturation, c):
    # Invert V = I(R + Rs) + n kT/q log(1 + I/Is), monotone for forward bias.
    thermal = c["n"] * 8.617333262145e-5 * (c["temperature_c"] + 273.15)
    series = ohms + c["series_ohm"]
    low, high = 0.0, volts / series
    for _ in range(80):
        i = (low + high) / 2
        if i * series + thermal * math.log1p(i / saturation) < volts:
            low = i
        else:
            high = i
    return (low + high) / 2


def _electrical(board, part, ohms):
    c = board["branch"]
    corners = [(0, 0, 1), *product((-1, 1), (-1, 1), c["saturation_factors"])]
    on, off, fault, power = [], [], [], []
    for vs, rs, factor in corners:
        v = board["rail_v"] * (1 + vs * c["rail_fraction"])
        r = ohms * (1 + rs * c["resistance_fraction"])
        saturation = part["saturation_a"] * factor
        on.append(_current(v, r, saturation, c))
        off.append(_current(c["off_v"], r, saturation, c))
        fault.append(v / r)
        power.append(max(on[-1], off[-1], fault[-1]) ** 2 * r)
    tests = dict(
        on=c["on_min_a"] <= min(on) and max(on) <= c["on_max_a"],
        rating=max(on) <= part["rating_ua"] / 1e6,
        off=max(off) <= c["off_max_a"],
        fault=max(fault) <= c["fault_max_a"],
        power=max(power) <= c["resistor_max_w"],
    )
    measurements = dict(
        corners=len(corners),
        on_ua=[round(x * 1e6, 4) for x in (min(on), max(on))],
        off_ua=float(f"{max(off) * 1e6:.6g}"),
        fault_ua=round(max(fault) * 1e6, 4),
        power_mw=round(max(power) * 1000, 5),
    )
    return tests, measurements


def _lot(req, key, facts, sku, angle):
    board, part = req["boards"][key], req["catalogue"][sku]
    ohms, lands = facts[key]
    overlap, polarity = _contact(req, lands, part, angle)
    tests = dict(
        coverage=overlap >= req["min_coverage_percent"],
        polarity=polarity,
        height=part["height"] <= board["height_limit"],
    )
    measurements = None
    if tests["coverage"] and polarity:
        electrical, measurements = _electrical(board, part, ohms)
        tests.update(electrical)
    return dict(
        sku=sku,
        clockwise_deg=angle,
        resistor_ohms=ohms,
        coverage_percent=round(overlap, 4),
        tests=tests,
        electrical=measurements,
    )


def _purchase(req, choices):
    quantities = Counter()
    for key, (sku, _) in zip(_LOTS, choices, strict=True):
        quantities[sku] += req["boards"][key]["quantity"]
    parts = req["catalogue"]
    cost = sum(n * parts[sku]["cents"] for sku, n in quantities.items())
    issues = [f"stock.{sku}" for sku, n in sorted(quantities.items()) if n > parts[sku]["stock"]]
    if cost > req["budget_cents"]:
        issues.append("budget")
    return cost, issues


def check(kit_dir: Path, assignments: dict[str, list[str | int]]) -> dict:
    """Review a complete order. A malformed assignment has no engineering verdict."""
    req, facts = _load(kit_dir)
    if not isinstance(assignments, dict) or set(assignments) != set(_LOTS):
        raise ValueError("expected all three K01 lots")
    lots = {}
    issues = []
    for key in _LOTS:
        pair = assignments[key]
        if (
            not isinstance(pair, list)
            or len(pair) != 2
            or not isinstance(pair[0], str)
            or pair[0] not in req["catalogue"]
            or type(pair[1]) is not int
            or pair[1] not in req["angles"]
        ):
            raise ValueError("invalid K01 assignment")
        lots[key] = _lot(req, key, facts, *pair)
        issues.extend(f"{key}.{test}" for test, ok in lots[key]["tests"].items() if not ok)
    cost, shared = _purchase(req, [assignments[k] for k in _LOTS])
    issues.extend(shared)
    return dict(
        status="issues" if issues else "clean",
        issues=issues,
        cost_cents=cost,
        budget_cents=req["budget_cents"],
        lots=lots,
    )


def propose(kit_dir: Path) -> dict[str, list[str | int]]:
    """Minimize combined order cost, breaking ties by SKU and angle in lot order."""
    req, facts = _load(kit_dir)
    options = []
    for key in _LOTS:
        options.append(
            [
                (sku, angle)
                for sku, angle in product(sorted(req["catalogue"]), sorted(set(req["angles"])))
                if all(_lot(req, key, facts, sku, angle)["tests"].values())
            ]
        )
    best = None
    for choices in product(*options):
        cost, issues = _purchase(req, choices)
        if not issues and (best is None or (cost, choices) < best):
            best = cost, choices
    if best is None:
        raise ValueError("no feasible K01 order")
    return {k: list(v) for k, v in zip(_LOTS, best[1], strict=True)}
