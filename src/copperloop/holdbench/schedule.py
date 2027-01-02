"""Stretch only the stimulus and stop time of the previous switching experiment."""

from math import exp

from ..lampbench import deck
from ..transferlab.contract import need

PRE = 200
HOLD = 20250
EDGE = 0.1
STOP = PRE + HOLD * 2
FAULTS = ("open", "short", "bridge", "injected")
LABELS = (*FAULTS, "released", "hot", "isolated")


def cases():
    return [(label, lamp) for label in LABELS for lamp in (6, 8)]


def state(label):
    return next(row for row in deck.EVENTS if row[0] == ("short" if label == "isolated" else label))


def netlist(graph, case):
    need(tuple(case) in cases(), "case")
    label, lamp = case
    mode = "isolated" if label == "isolated" else "normal"
    previous = deck.netlist(graph, ("joint", 12.0, 5.0, lamp, mode, 50)).decode()
    _, ohms, external, temp = state(label)

    def wave(name, base, val):
        if val == base:
            return f"V{name} {name} 0 {base:.11g}"
        return f"V{name} {name} 0 PWL(0 {base:.11g} {PRE}u {base:.11g} {PRE + EDGE}u {val:.11g} {PRE + HOLD}u {val:.11g} {PRE + HOLD + EDGE}u {base:.11g})"

    lines = {
        "Vrwire": wave("rwire", 1000, ohms),
        "Vext": wave("ext", 0, external),
        "Vntc": wave("ntc", 10000, 1e4 * exp(3950 * (1 / (273.15 + temp) - 1 / 298.15))),
        "tran": f"tran 50n {STOP}u 0 50n uic",
    }
    result = []
    for line in previous.splitlines():
        result.append(lines.pop(line.split()[0], line))
    need(not lines, "deck change")
    return ("\n".join(result) + "\n").encode("ascii")
