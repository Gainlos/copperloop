"""Two bounded engineering comparators. Neither is a witness or a general autorouter."""

from itertools import product

import numpy as np

from ..functional.spec import si
from .kit import VALUES


def layout(family, r1, r2, c1, *, split=False):
    mix = family == "mix"
    nets = {"R1": ["VIN", "OUT"], "R2": ["OUT" if mix else "VIN", "A"], "C1": ["OUT", "GND"]}
    place = {"R1": [9, 8, "H"], "R2": [23, 8, "V"] if mix else [9, 17, "H"], "C1": [31, 8, "V"]}
    bom = {"R1": r1, "R2": r2, "C1": c1}
    tracks = []

    def wire(net, *coords):
        tracks.append(
            {
                "net": net,
                "layer": "B.Cu" if net == "GND" else "F.Cu",
                "points": [list(p) for p in coords],
            }
        )

    wire("VIN", (3, 8), (6, 8), (9, 8))
    start = 15
    if split:
        # A development-only structural alternate for the bridge self-test.
        nets["R1"][1] = "B"
        nets["R3"] = ["B", "OUT"]
        place["R3"] = [18, 8, "H"]
        bom["R3"] = "330R"
        wire("B", (15, 8), (18, 8))
        start = 24
    if mix:
        wire("OUT", (start, 8), (23, 8), (31, 8), (41, 8))
        wire("A", (23, 14), (23, 17), (21, 17))
    else:
        wire("VIN", (6, 8), (6, 17), (9, 17))
        wire("A", (15, 17), (21, 17))
        wire("OUT", (start, 8), (31, 8), (41, 8))
    if mix:
        # R2's plated signal pad at (23, 14) also occupies the back layer.
        wire("GND", (3, 14), (3, 23), (21, 23), (31, 23), (31, 14), (41, 14))
    else:
        wire("GND", (3, 14), (31, 14), (41, 14))
        wire("GND", (31, 14), (31, 23), (21, 23))
    return dict(netlist=nets, bom=bom, place=place, tracks=tracks)


def choose(task, arm):
    family = task["family"]
    if arm == "fixed":
        return layout(family, "10k", "10k", "10n")
    if arm != "search":
        raise ValueError("baseline")
    # Evaluate the full stock cross-product for this fixed graph. Search has
    # no access to qualification evidence or any candidate designs.
    options = list(product(VALUES["R"], VALUES["R"], VALUES["C"]))
    stock = np.array([[si(x) for x in opt] for opt in options])
    corners = np.array([(0, 0, 0), *product((-1, 1), repeat=3)])
    r, s, c = (stock[:, None, :] * (1 + corners * [0.01, 0.01, 0.10])).transpose(2, 0, 1)
    worst = np.full(len(options), np.inf)
    for case in task["cases"]:
        vin = case["vin"]
        admittance = 1 / r + 1 / case["load"] + 2j * np.pi * case["hz"] * c
        if family == "mix":
            a = case["aux"]
            out = (vin / r + a / s) / (admittance + 1 / s)
        else:
            a = vin * case["aux"] / (case["aux"] + s)
            out = vin / r / admittance
        for name, (lo, hi) in case["checks"].items():
            value = abs({"out": out, "a": a, "diff": out - a}[name])
            margin = np.minimum(value - lo, hi - value) / (hi - lo)
            worst = np.minimum(worst, margin.min(axis=1))
    return layout(family, *options[int(np.argmax(worst))])
