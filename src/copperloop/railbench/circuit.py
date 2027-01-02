"""Catalog net specification, four candidate layouts and static load corners."""

from itertools import product

from ..surgelab import network
from ..transferlab.contract import need

BOTTOM = {49900: "RC0603FR-0749K9L", 51000: "RC0603FR-0751KL"}
INJECT = {3300: "CGA3E2X7R2A332K080AA", 2200: "C1608C0G1H222J080AA"}
PARTS = {
    "U5": ("LM5164DDAR", ["GND", "VIN", "ENABLE", "RON", "FB", "PG", "BST", "SW", "GND"]),
    "U6": ("TPS7A2450DBVR", ["V12", "GND", "V12", "GND", "V5"]),
    "R17": ("CRCW06031M00FKEAHP", ["VIN", "ENABLE"]),
    "R18": ("CRCW060382K0FKEAHP", ["ENABLE", "GND"]),
    "R19": ("TNPW0603100KBYEA", ["RON", "GND"]),
    "R20": ("RC0603FR-07453KL", ["V12", "FB"]),
    "R22": ("RC0603FR-07453KL", ["SW", "RAMP"]),
    "R23": ("CRCW060382K0FKEAHP", ["V5", "PG"]),
    "C8": ("GCM155R71H222KA37D", ["BST", "SW"]),
    "C9": ("TMK325B7226KMHT", ["V12", "GND"]),
    "C10": ("TMK325B7226KMHT", ["V12", "GND"]),
    "C12": ("C0603C560J5GACTU", ["RAMP", "FB"]),
    "C13": ("C3216X7R1E475K160AC", ["V12", "GND"]),
    "C14": ("C3216X7R1E475K160AC", ["V5", "GND"]),
    "L2": ("MSS1246T-683MLB", ["SW", "V12"]),
}


def graph(r, c):
    parts = {**PARTS, "R21": (BOTTOM[r], ["FB", "GND"]), "C11": (INJECT[c], ["RAMP", "V12"])}
    return {ref: dict(mpn=mpn, nets=list(wires)) for ref, (mpn, wires) in parts.items()}


# first two terms vary in an opposing direction on the divider
CONDITIONS = {
    "nominal": (1.2, 1, 1, 1, 1, 1, 1, 5.0),
    "low": (1.181, 0.99, 1.01, 1.1, 0.8, 0.6, 0.999, 4.90),
    "high": (1.218, 1.01, 0.99, 0.9, 1.2, 0.6, 1.001, 5.10),
    "thin": (1.2, 1, 1, 1, 0.8, 0.35, 1, 5.0),
    "heavy": (1.2, 1, 1, 1, 1.2, 1.10, 1, 5.0),
}


def suite():
    return list(product(BOTTOM, INJECT, CONDITIONS, (36, 45, 54), (6, 8)))


def rail(vbat, profile):
    # The operating-point approximation in v95 has constant power, only
    # implicit DC feedback. Transfer this value as a fixed driving source.
    param = network.params("bias10", dict(low="early", high="late").get(profile, "nominal"))
    rg = param["rg"]
    low, high = 20.0, float(vbat)
    for _ in range(64):
        v = (low + high) / 2
        i = 6 / v + v / param["bleed"]
        gate = v + param["vth"] + i / param["gm"]
        z = max((gate - param["zener"]) / 120 + 0.004, 0)
        estimate = gate + z * rg + (i + z) * 2.6 + param["vf"]
        if estimate > vbat:
            high = v
        else:
            low = v
    need(21 < low < vbat and abs(estimate - vbat) < 1e-6, "operating point")
    return round(low, 9)


def params(case, step=10, mode=0):
    bottom, cap, profile, vbat, string = case
    need(tuple(case) in suite() and step in (5, 10) and mode in (0, 1, 2), "experiment")
    ref, t, b, c, inductance, co, ron, ldo = CONDITIONS[profile]
    return [
        step,
        mode,
        rail(vbat, profile),
        ref,
        453000 * t,
        bottom * b,
        cap * 0.000001 * c,
        68 * inductance,
        53.5 * co,
        100 * ron,
        ldo,
        4.9 * co,
        string,
    ]
