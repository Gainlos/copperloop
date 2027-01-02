"""Small disclosed palette and physical terminal assignments for the lamp stage."""

from itertools import product

from ..transferlab.contract import need

NTC = "NTCSI0603E3103FHHT"
SHUNTS = {0.33: "WSL2010R3300FEA", 0.50: "WSL2010R5000FEA", 1.0: "CRCW12061R00FKEAHP"}
CODES = {
    267: "TNPW0402267RBEED",
    352: "TNPW0603352RBEEA",
    432: "TNPW0805432RBEEA",
    475: "TNPW1206475RBEEA",
    560: "TNPW0402560RBEED",
    620: "CRCW0603620RFKEA",
    909: "TNPW0603909RBEEA",
    1090: "TNPW08051K09BEEA",
    1210: "TNPW04021K21BEED",
    1400: "TNPW12061K40BEEA",
    1600: "CRCW06031K60FKEAHP",
    2000: "0402WGF2001TCE",
    2230: "TNPW06032K23BEEA",
    2610: "TNPW04022K61BEED",
    2870: "TNPW08052K87BEEA",
    3480: "TNPW12063K48BEEA",
    4810: "TNPW04024K81BEED",
    4930: "TNPW06034K93BEEA",
    6040: "CRCW06036K04FKED",
    6800: "TNPW08056K80BEEA",
    8190: "TNPW12068K19BEEA",
    8980: "TNPW04028K98BEED",
    11000: "TNPW060311K0BEEA",
    25800: "TNPW060325K8BEEA",
}
MODES = ("fixed", "upper", "lower", "series", "parallel")
TEMPS = (25, 60, 75, 90)
FIXED = {
    "U2": ("AL8805W5-7", ["SWL", "GND", "CTRL", "I_LED", "V12"]),
    "U3": ("SN74LVC1G3157DBVR", ["DIM", "GND", "TAIL", "CTRL", "V5", "BRAKE"]),
    "U4": ("LM4040D30IDBZR", ["V3", "GND", "GND"]),
    "R9": (CODES[620], ["V5", "V3"]),
    "D1": ("SS14-E3/61T", ["V12", "SWL"]),
    "L1": ("SDR0604-331KL", ["LED_K", "SWL"]),
    "J4": ("1715721", ["I_LED", "LED_K"]),
    "C3": ("C3216X7R1E475K160AC", ["V12", "GND"]),
    "C4": ("CL10B104KB8NNNC", ["V5", "GND"]),
}


def tolerance(v):
    return 0.001 if CODES[v].startswith("TNPW") else 0.01


def branches(mode):
    need(mode in MODES, "branch")
    if mode in ("upper", "lower"):
        return ((mode, v, 0) for v in CODES)
    return ((mode, a, b) for a, b in product(CODES, repeat=2))


def connect(tail, brake, shunt):
    form, u, v = tail
    mode, a, b = brake
    need(form == "fixed" and mode in MODES and ((mode in ("upper", "lower")) == (b == 0)), "layout")
    parts = {
        **FIXED,
        "R10": (SHUNTS[shunt], ["V12", "I_LED"]),
        "R11": (CODES[u], ["V3", "TAIL"]),
        "R12": (CODES[v], ["TAIL", "GND"]),
    }
    if mode == "upper":
        parts["TH1"] = (NTC, ["V3", "DIM"])
        parts["R13"] = (CODES[a], ["DIM", "GND"])
    else:
        parts["R13"] = (CODES[a], ["V3", "DIM"])
        if mode != "lower":
            parts["R14"] = (CODES[b], ["DIM", "MID" if mode == "series" else "GND"])
        if mode != "fixed":
            parts["TH1"] = (NTC, ["MID" if mode == "series" else "DIM", "GND"])
    return {k: dict(mpn=mpn, nets=list(wires)) for k, (mpn, wires) in sorted(parts.items())}
