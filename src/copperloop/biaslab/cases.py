"""Read a reviewed data projection, then expand a finite passive-load grid."""

from itertools import product

PINS = {
    "C20": ["A2_OUT", "GND"],
    "R30": ["SYS5", "A2_OUT"],
    "R31": ["A2_OUT", "GND"],
    "R32": ["A2_OUT", "A2_SENSE"],
    "R33": ["A2_SENSE", "GND"],
    "R34": ["REF_LOW", "A2_LOW"],
    "R35": ["A2_LOW", "GND"],
    "R36": ["REF_HIGH", "A2_HIGH"],
    "R37": ["A2_HIGH", "GND"],
    "U12": ["A2_ABOVE", "GND", "A2_SENSE", "A2_LOW", "REF_LOW", "VDD3V3"],
    "U13": ["A2_BELOW", "GND", "A2_HIGH", "A2_SENSE", "REF_HIGH", "VDD3V3"],
    "U11": ["SYS5", "GND", "A2_EN", "A2_OK", "A2_LIMIT", "A2_OUT"],
    "J7": ["A2_OUT", "GND"],
}
AXES = (("remove", "release", "held"), (4750, 5250), (100, 120), (0, 50, 150), (0, 500, 2000))
TICKS = tuple(range(50, 25001, 50))
STEPS = (10, 5)


def demand(check, name):
    if not check:
        raise ValueError(name)


def cases():
    return [
        {"mode": m, "mv": s, "percent": k, "leak_ua": leakage, "extra_nf": c}
        for m, s, k, leakage, c in product(*AXES)
    ]


def initial(spec, case):
    return (
        5.25
        if case["mode"] == "remove"
        else (case["mv"] / 1000 / spec["R30"] - case["leak_ua"] / 1e6)
        / (1 + 1 / spec["R30"] + 1 / spec["R31"] + 1 / (spec["R32"] + spec["R33"]))
    )


def capacitance(spec, case):
    return spec["C20"] * case["percent"] / 100 + case["extra_nf"] / 1e9


def probes():
    # 10 Mohm approximates a disconnected resistor within an explicit stress case.
    return {
        "intact": {},
        "missing-bleed": {"R31": 1e7},
        "open-feed": {"R30": 1e7},
        "short-output": {"R31": 1.0},
        "open-sense": {"R32": 1e7},
        "sense-grounded": {"R33": 1.0},
    }


def controls():
    return [
        row
        for row in cases()
        if row["mv"] == 4750
        and row["percent"] == 100
        and row["leak_ua"] == 0
        and row["extra_nf"] == 0
    ]
