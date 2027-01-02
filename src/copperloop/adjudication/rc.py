"""Independent AC readback for the bounded R/C domain.

At a positive frequency each admittance is in the closed first quadrant.
Eliminate each unknown node by a star–mesh transform, storing interpolation
weights for reverse substitution. All operations use 48 decimal digits.
No matrix solver, participant estimator or SPICE value parser is imported.
"""

import re
from dataclasses import dataclass
from decimal import Decimal as D
from decimal import localcontext
from itertools import combinations, product

ZERO = D(0)
TAU = D("6.28318530717958647692528676655900576839433879875021")
SCALE = {"R": D(1), "k": D(1000), "n": D("1e-9")}


@dataclass(frozen=True)
class Complex:
    x: D = ZERO
    y: D = ZERO

    def __add__(self, other):
        return Complex(self.x + other.x, self.y + other.y)

    def __sub__(self, other):
        return Complex(self.x - other.x, self.y - other.y)

    def __mul__(self, other):
        return Complex(self.x * other.x - self.y * other.y, self.x * other.y + self.y * other.x)

    def __truediv__(self, other):
        norm = other.x**2 + other.y**2
        if not norm:
            raise ValueError("unreferenced_ac_node")
        return Complex(
            (self.x * other.x + self.y * other.y) / norm,
            (self.y * other.x - self.x * other.y) / norm,
        )

    def magnitude(self):
        return (self.x**2 + self.y**2).sqrt()


def values(bom, signs):
    result = {}
    for ref, sign in zip(sorted(bom), signs, strict=True):
        item = bom[ref]
        if not re.fullmatch(r"[RC][1-9]\d*", ref) or not re.fullmatch(r"\d+(?:\.\d+)?[Rkn]", item):
            raise ValueError("unsupported_part")
        if ref.startswith("C") != item.endswith("n") or sign not in (-1, 0, 1):
            raise ValueError("part_or_corner")
        tolerance = D("0.10") if ref.startswith("C") else D("0.01")
        result[ref] = D(item[:-1]) * SCALE[item[-1]] * (1 + sign * tolerance)
        if not result[ref].is_finite() or result[ref] <= 0:
            raise ValueError("invalid_value")
    return result


def solve(family, case, nets, parts):
    if (
        family not in {"bridge", "split", "mix"}
        or not case["hz"] > 0
        or len(parts) > 5
        or set(nets) != set(parts)
        or not case["load"] > 0
    ):
        raise ValueError("unsupported_network")
    fixed = {"GND": Complex(), "VIN": Complex(D(str(case["vin"])))}
    graph = {}

    def branch(a, b, y):
        if a == b or {a, b} - {"GND", "VIN", "A", "B", "OUT"}:
            raise ValueError("invalid_branch")
        for p, q in ((a, b), (b, a)):
            edges = graph.setdefault(p, {})
            edges[q] = edges.get(q, Complex()) + y

    for ref, (a, b) in nets.items():
        value = parts[ref]
        if ref.startswith("C"):
            y = Complex(ZERO, TAU * case["hz"] * value)
        elif ref.startswith("R"):
            y = Complex(1 / value)
        else:
            raise ValueError("unsupported_branch")
        branch(a, b, y)
    if not {"VIN", "OUT", "A"} <= graph.keys():
        raise ValueError("missing_terminal")
    branch("OUT", "GND", Complex(1 / D(str(case["load"]))))
    if family == "mix":
        fixed["A"] = Complex(D(str(case["aux"])))
    else:
        if not case["aux"] > 0:
            raise ValueError("invalid_load")
        branch("A", "GND", Complex(1 / D(str(case["aux"]))))
    undo = []
    for node in sorted(graph.keys() - fixed.keys()):
        star = graph.pop(node)
        total = sum(star.values(), Complex())
        if total == Complex():
            raise ValueError("unreferenced_ac_node")
        undo.append((node, {p: g / total for p, g in star.items()}))
        for p in star:
            del graph[p][node]
        for p, q in combinations(star, 2):
            branch(p, q, star[p] * star[q] / total)
    for node, weights in reversed(undo):
        fixed[node] = sum((fixed[n] * w for n, w in weights.items()), Complex())
    return {
        "a": fixed["A"].magnitude(),
        "out": fixed["OUT"].magnitude(),
        "diff": (fixed["OUT"] - fixed["A"]).magnitude(),
    }


def sweep(task, nets, bom):
    """Preserve named axes. Compare complete sets, never pair probes by position."""
    result = {}
    with localcontext() as ctx:
        ctx.prec = 48
        for i, case in enumerate(task["cases"]):
            for signs in [(0,) * len(bom), *product((-1, 1), repeat=len(bom))]:
                corner = (
                    "nominal" if not any(signs) else "".join("+" if n > 0 else "-" for n in signs)
                )
                signals = solve(task["family"], case, nets, values(bom, signs))
                for signal, (low, high) in case["checks"].items():
                    result[(i, corner, signal)] = (signals[signal], D(str(low)), D(str(high)))
    if not result:
        raise ValueError("empty_sweep")
    return result
