"""Reconstruct and solve both loaded divider circuits from ordered terminals.

No calls to the search module, predicted margins, topology labels or settings.
"""

from functools import lru_cache
from itertools import product

import numpy as np

from ..transferlab.contract import need
from . import stock as s

NAMES = (
    "bias",
    "shunt",
    "tail_hi",
    "tail_lo",
    "dim_a",
    "dim_b",
    "ntc",
    "beta",
    "rail",
    "ref",
    "tail_leak",
    "dim_leak",
    "switch",
    "pull",
    "threshold",
)
OHMS = {v: k for k, v in s.CODES.items()}
SENSE = {v: k for k, v in s.SHUNTS.items()}


def inspect(parts):
    need(
        type(parts) is dict
        and all(
            type(p) is dict
            and set(p) == {"mpn", "nets"}
            and type(p["nets"]) is list
            and len(p["nets"]) >= 2
            for p in parts.values()
        ),
        "syntax",
    )
    for k, (mpn, nets) in s.FIXED.items():
        need(parts.get(k) == dict(mpn=mpn, nets=nets), "interface")
    base = set(s.FIXED) | {"R10", "R11", "R12", "R13"}
    need(base <= set(parts) <= base | {"R14", "TH1"}, "missing parts")
    need(parts["R10"]["mpn"] in SENSE and parts["R10"]["nets"] == ["V12", "I_LED"], "shunt")
    expected = {"R11": ["V3", "TAIL"], "R12": ["TAIL", "GND"]}
    for k, nets in expected.items():
        need(parts[k]["nets"] == nets, "tail")
    for k in ("R11", "R12", "R13", "R14"):
        if k in parts:
            need(parts[k]["mpn"] in OHMS, "resistor")
    if "TH1" in parts:
        need(parts["TH1"]["mpn"] == s.NTC, "temperature")
    branch = [parts[k]["nets"] for k in ("R13", "R14", "TH1") if k in parts]
    if "TH1" in parts and "R14" not in parts:
        allowed = [[["DIM", "GND"], ["V3", "DIM"]], [["V3", "DIM"], ["DIM", "GND"]]]
    elif "TH1" in parts:
        allowed = [
            [["V3", "DIM"], ["DIM", "GND"], ["DIM", "GND"]],
            [["V3", "DIM"], ["DIM", "MID"], ["MID", "GND"]],
        ]
    else:
        allowed = [[["V3", "DIM"], ["DIM", "GND"]]]
    need(branch in allowed, "branch connectivity")
    return ["TAIL", "DIM", "CTRL"] + (["MID"] if any("MID" in row for row in branch) else [])


@lru_cache(maxsize=1)
def corners():
    signs = np.array(list(product((-1.0, 1.0), repeat=len(NAMES)))).T.copy()
    signs.flags.writeable = False
    return signs


def solve(parts, temp, pressed, signs):
    names = inspect(parts)
    n = signs.shape[1]
    even = dict(zip(NAMES, signs, strict=True))
    fixed = {"GND": 0.0, "V3": 3 + 0.072 * even["ref"], "REF": 2.5}
    incidence = []
    g = []
    offsets = []
    resistors = {}

    def edge(p, q, r):
        incidence.append([int(p == x) - int(q == x) for x in names])
        offsets.append(np.broadcast_to(fixed.get(q, 0.0) - fixed.get(p, 0.0), (n,)))
        g.append(1 / r)

    for ref, key in zip(
        ("R11", "R12", "R13", "R14"), ("tail_hi", "tail_lo", "dim_a", "dim_b"), strict=True
    ):
        if ref not in parts:
            continue
        code = parts[ref]["mpn"]
        tol = 0.001 if code.startswith("TNPW") else 0.01
        resistors[ref] = OHMS[code] * (1 + tol * even[key])
    if "TH1" in parts:
        resistors["TH1"] = (
            1e4
            * (1 + 0.01 * even["ntc"])
            * np.exp(3950 * (1 + 0.03 * even["beta"]) * (25 - temp) / (298.15 * (temp + 273.15)))
        )
    for ref, r in resistors.items():
        edge(*parts[ref]["nets"], r)
    edge(
        "CTRL",
        "DIM" if pressed else "TAIL",
        np.where(even["switch"] == 0, 5.0, 10.5 + 9.5 * even["switch"]),
    )
    edge("REF", "CTRL", 50000 + 10000 * even["pull"])
    a = np.array(incidence, dtype=float)
    gain = np.array(g).T[:, :, None] * a
    source = np.sum(gain * np.array(offsets).T[:, :, None], axis=1)
    source[:, 0] += even["tail_leak"] * 1e-6
    source[:, 1] += even["dim_leak"] * 1e-6
    solution = np.linalg.solve(a.T @ gain, source[:, :, None])[:, :, 0]
    v = {**fixed, **dict(zip(names, solution.T, strict=True))}
    cathode = (5 + 0.25 * even["rail"] - v["V3"]) / (620 * (1 + 0.01 * even["bias"]))
    peak = np.zeros(n)
    therm = np.zeros(n)
    for ref, r in resistors.items():
        p, q = parts[ref]["nets"]
        current = (v[p] - v[q]) / r
        if p == "V3":
            cathode -= current
        mw = current**2 * r * 1000
        peak = np.maximum(peak, mw)
        if ref == "TH1":
            therm = mw
    ctrl = v["CTRL"]
    current = (
        (100 + 5 * even["threshold"])
        * np.minimum(1, ctrl / 2.5)
        / (SENSE[parts["R10"]["mpn"]] * (1 + 0.01 * even["shunt"]))
    )
    result = dict(current=current, ctrl=ctrl, cathode=cathode * 1000, max_mw=peak, ntc_mw=therm)
    need(all(np.isfinite(x).all() for x in result.values()), "nonfinite")
    return result


def metric(v):
    return round(float(v), 7)


def evaluate(parts, stress=True):
    data = corners() if stress else np.zeros((len(NAMES), 1))
    rows = []
    failures = set()
    prev = None
    for pressed, temp in [(False, 25), *((True, t) for t in (25, 60, 75, 90))]:
        result = solve(parts, temp, pressed, data)
        current = result["current"]
        if result["ctrl"].min() < 0.5 or result["ctrl"].max() > 5.5:
            failures.add("control")
        if result["cathode"].min() < 0.082 or result["cathode"].max() > 15:
            failures.add("reference")
        if result["max_mw"].max() > 40:
            failures.add("divider_power")
        if temp == 25 or temp == 90:
            low, high = (45, 55) if not pressed else (180, 220) if temp == 25 else (50, 100)
            if current.min() < low or current.max() > high:
                failures.add("tail" if not pressed else "cold" if temp == 25 else "hot")
        delta = None
        if pressed:
            if prev is not None:
                delta = metric((prev - current).min())
                if delta <= 0:
                    failures.add("slope")
            prev = current
        rows.append(
            dict(
                brake=pressed,
                temp=temp,
                min_drop_ma=delta,
                witness=[int(current.round(7).argmin()), int(current.round(7).argmax())],
                **{k: [metric(v.min()), metric(v.max())] for k, v in result.items()},
            )
        )
    return dict(points=data.shape[1] * len(rows), failures=sorted(failures), readings=rows)
