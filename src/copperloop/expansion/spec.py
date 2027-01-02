"""An auxiliary connector on the already verified D05 sensor rail."""

from dataclasses import asdict, dataclass
from hashlib import sha256
from itertools import product
from pathlib import Path

from ..design.contract import GRID, LOCATIONS, SIZE
from ..functional.spec import Check, si, tolerance
from ..stress.brief import STRESS
from ..suite.audit import EXPECTED, read
from ..suite.pack import digest, require

PROTOCOL = "copperloop-shared-supply-1"
KEY = "P01"
SOURCE = 4
TAPS = ("VIN", "A", "OUT")
J3 = [41, 18, "V"]
STOCK_R = [
    "330R",
    "390R",
    "470R",
    "560R",
    "620R",
    "680R",
    "750R",
    "820R",
    "910R",
    "1k",
    "1.1k",
    "1.2k",
    "1.5k",
    "1.8k",
    "2.2k",
    "3.3k",
]
STOCK_C = [
    "100n",
    "150n",
    "220n",
    "330n",
    "470n",
    "680n",
    "1u",
    "1.2u",
    "1.5u",
    "1.8u",
    "2.2u",
    "2.7u",
    "3.3u",
    "4.7u",
]
LOT = 50
CAP = 26
REFS = ("R1", "R2", "R3", "C1", "C2", "C3")


def base():
    path = Path(__file__).with_name("base.json")
    code = digest({"design.json": sha256(path.read_bytes()).hexdigest()})
    require(code == read(EXPECTED)["design-d05"]["oracle"]["artifact_sha256"], "D05 changed")
    return read(path)


@dataclass(frozen=True)
class Event:
    key: str
    start: float
    level: float
    width_us: int
    sensor_ohm: float
    sensor_a: float
    aux_ohm: float
    aux_a: float
    checks: tuple


def aux(t, low):
    return Check("vaux", t, low, 5)


def events():
    extra = {
        "sag": (aux(200, 4.2), aux(4000, 4.4)),
        "burst": (aux(500, 4.2), aux(3000, 4.4)),
        "combined": tuple(aux(t, 4.2) for t in (100, 200, 250, 500, 1000)),
        "near_short": (aux(100, 4.38),),
    }
    for s in STRESS.scenarios:
        yield Event(
            s.key,
            s.dc,
            s.level,
            s.width_us,
            s.load_ohm,
            s.sink_a,
            10000,
            0.00025 if s.sink_a else 0,
            s.checks + extra[s.key],
        )
    yield Event(
        "accessory_fault",
        5,
        5,
        0,
        100000,
        0,
        1,
        0,
        (Check("vout", 100, 4.94, 5), Check("isupply", 100, 0, 0.0075)),
    )
    yield Event(
        "startup", 0, 5, 0, 100000, 0, 10000, 0, (aux(4000, 4), Check("vout", 10000, 4.75, 5))
    )


EVENTS = tuple(events())


def corners():
    yield "nominal", dict.fromkeys(REFS, 1.0)
    for bits in product((-1, 1), repeat=len(REFS)):
        yield (
            "".join("-" if b < 0 else "+" for b in bits),
            {r: 1 + b * tolerance(r) for r, b in zip(REFS, bits, strict=True)},
        )


def catalogue():
    items = {"J3": dict(stock=75, cents=5)}
    for label in STOCK_R + ["220R"]:
        items[label] = dict(stock=150, cents=2, value_si=si(label))
    for label in STOCK_C:
        value = si(label)
        cost = 2 if value < 1e-6 else 3 if value <= 1.8e-6 else 4 if value < 3.3e-6 else 5
        items[label] = dict(stock=100, cents=cost, value_si=value)
    return items


def purchase(bom):
    from collections import Counter

    stock = catalogue()
    counts = Counter([*bom.values(), "J3"])
    cost = sum(stock[v]["cents"] * n for v, n in counts.items())
    shortage = {
        v: n * LOT - stock[v]["stock"] for v, n in counts.items() if n * LOT > stock[v]["stock"]
    }
    return dict(cents=cost, lot=LOT, shortage=shortage, within_budget=cost <= CAP)


def public():
    return dict(
        protocol=PROTOCOL,
        key=KEY,
        source_ohm=SOURCE,
        taps=TAPS,
        existing=base(),
        ports=LOCATIONS | {"J3": J3},
        grid_mm=GRID,
        board=SIZE,
        new_stock=dict(R3=STOCK_R, C3=STOCK_C),
        catalogue=catalogue(),
        lot=LOT,
        max_cents=CAP,
        tolerances={r: tolerance(r) for r in REFS},
        events=[asdict(s) for s in EVENTS],
    )
