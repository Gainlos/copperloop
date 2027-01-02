"""Synthetic purchasing exercise. Prices, inventory and ratings are benchmark fixtures."""

from collections import Counter
from dataclasses import asdict, dataclass
from itertools import product

from .schematic import package

LOT = 50
MIN_RATING = 6.3
LIMITS = {"F01": 18, "F02": 26, "F03": 24, "F04": 36}
# Labels with a low-voltage economy variant. The alternative always meets the rating.
LOW_VOLTAGE = {"15n", "22n", "27n", "47n", "68n", "470n", "2.2u"}
CAP_CENTS = {"220n": 6, "470n": 6, "1u": 10, "2.2u": 12, "4.7u": 15}


@dataclass(frozen=True)
class SKU:
    code: str
    footprint: str
    value: str
    rated_v: float
    available: int
    cents: int


def catalogue(task):
    items = {"J-V-PORT": SKU("J-V-PORT", "CL:J-V", "PORT", 12, 200, 6)}
    for p in task.parts:
        pkg = package(p.ref, p.b)
        for value in p.stock:
            prefix = f"{pkg}-{value}-"
            base = 2 if p.ref.startswith("R") else CAP_CENTS.get(value, 4)
            items[prefix + "A"] = SKU(
                prefix + "A", "CL:" + pkg, value, 4 if value in LOW_VOLTAGE else 10, 80, base
            )
            items[prefix + "B"] = SKU(prefix + "B", "CL:" + pkg, value, 16, 200, base + 2)
    return items


def requirements(task):
    return dict(
        units=LOT,
        minimum_rated_v=MIN_RATING,
        max_cents_per_unit=LIMITS[task.key],
        catalogue=[asdict(sku) for sku in catalogue(task).values()],
    )


def expected(task, choices):
    devices = {"J1": ("CL:J-V", "PORT"), "J2": ("CL:J-V", "PORT")}
    devices.update({p.ref: ("CL:" + package(p.ref, p.b), choices[p.ref]) for p in task.parts})
    return devices


def bom_bytes(selection):
    return (
        "reference,sku\n" + "".join(f"{ref},{sku}\n" for ref, sku in sorted(selection.items()))
    ).encode()


def parse_bom(data, task):
    try:
        lines = data.decode("ascii").splitlines()
    except UnicodeError as exc:
        raise ValueError("bom_encoding") from exc
    if not lines or lines[0] != "reference,sku":
        raise ValueError("bom_header")
    choices = {}
    for ln in lines[1:]:
        fields = ln.split(",")
        if len(fields) != 2 or fields[0] in choices:
            raise ValueError("bom_row_or_duplicate")
        choices[fields[0]] = fields[1]
    if choices.keys() != expected(task, task.initial).keys():
        raise ValueError("bom_references")
    if not set(choices.values()) <= catalogue(task).keys():
        raise ValueError("bom_unknown_sku")
    return choices


def violations(task, devices, selection):
    stock = catalogue(task)
    counts = Counter(selection.values())
    cost = sum(stock[code].cents * n for code, n in counts.items())
    issues = []
    for ref, (footprint, value) in devices.items():
        item = stock[selection[ref]]
        if item.footprint != footprint:
            issues.append(dict(rule="footprint", ref=ref))
        if item.value != value:
            issues.append(dict(rule="value", ref=ref))
        if item.rated_v < MIN_RATING:
            issues.append(dict(rule="rating", ref=ref))
    for code, n in sorted(counts.items()):
        if n * LOT > stock[code].available:
            issues.append(
                dict(rule="stock", sku=code, required=LOT * n, available=stock[code].available)
            )
    if cost > LIMITS[task.key]:
        issues.append(dict(rule="cost", limit=LIMITS[task.key]))
    return dict(issues=issues, cents=cost, lot_cents=cost * LOT, lines=len(counts))


def purchase(task, choices, *, constrained=True):
    """Cheapest source per device, using bulk stock across references if constrained."""
    parts = expected(task, choices)
    stock = catalogue(task)
    options = [
        [
            item
            for item in stock.values()
            if (item.footprint, item.value) == target
            and (not constrained or item.rated_v >= MIN_RATING)
        ]
        for target in parts.values()
    ]

    def rank(items):
        return sum(s.cents for s in items), tuple(s.code for s in items)

    for items in sorted(product(*options), key=rank):
        order = {ref: item.code for ref, item in zip(parts, items, strict=True)}
        if not constrained or not violations(task, parts, order)["issues"]:
            return order
    return None
