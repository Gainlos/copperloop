"""Constrained design language. Never run arbitrary KiCad, simulator or script input."""

import json
import re
from collections import Counter
from dataclasses import asdict, dataclass
from hashlib import sha256
from pathlib import Path

from ..functional.fixture import InvalidArtifact
from ..functional.grade import write_json
from ..functional.spec import TASKS as FIXTURES
from ..functional.spec import si, tolerance

PROTOCOL = "copperloop-blank-board-1"
GRID = 1.27
SIZE = (44, 26)
PITCH = 6
EDGE = 2
GAP = 3
PORTS = {"J1": ("VIN", "GND"), "J2": ("OUT", "GND")}
LOCATIONS = {"J1": (3, 8, "V"), "J2": (41, 8, "V")}
NETS = ("GND", "VIN", "OUT", "A", "B")
LAYERS = ("F.Cu", "B.Cu")
MAX_PARTS = 5
MAX_LINES = 128
MAX_BYTES = 32768
LOT = 50
BUDGET = 20
VALUES = {
    "R": [
        "100R",
        "220R",
        "330R",
        "470R",
        "680R",
        "1k",
        "2k",
        "2.2k",
        "3.3k",
        "4.7k",
        "5.1k",
        "6.8k",
        "10k",
        "15k",
        "22k",
        "33k",
        "47k",
    ],
    "C": [
        "10n",
        "15n",
        "22n",
        "27n",
        "33n",
        "47n",
        "56n",
        "68n",
        "100n",
        "150n",
        "220n",
        "470n",
        "1u",
        "2.2u",
        "4.7u",
    ],
}
STOCK = {
    label: dict(
        kind=kind,
        value_si=si(label),
        tolerance=tolerance(kind),
        stock=100 if kind == "C" else 150,
        unit_cents=2 if kind == "R" else 3 if si(label) < 1e-6 else 5,
    )
    for kind, labels in VALUES.items()
    for label in labels
}


@dataclass(frozen=True)
class Brief:
    key: str
    brief: str
    scenarios: tuple

    def public(self):
        return dict(
            protocol=PROTOCOL,
            **asdict(self),
            stock=STOCK,
            lot=LOT,
            budget_cents_per_board=BUDGET,
            max_parts=MAX_PARTS,
            nets=NETS,
            layers=LAYERS,
            pitch=PITCH,
            ports=PORTS,
            fixed=LOCATIONS,
            board=SIZE,
            units_mm=GRID,
            minimum_pad_center_to_edge=EDGE,
            minimum_body_gap=GAP,
            max_segments=MAX_LINES,
            max_bytes=MAX_BYTES,
        )


TASKS = {f"D{k[1:]}": Brief(f"D{k[1:]}", t.brief, t.scenarios) for k, t in FIXTURES.items()}
BLANK = dict(netlist={}, bom={}, place={}, tracks=[])


def endpoints(x, y, axis):
    return (x, y), (x + PITCH, y) if axis == "H" else (x, y + PITCH)


def mechanical(place):
    bodies = {}
    issues = []
    for ref, location in (LOCATIONS | place).items():
        (x, y), (u, v) = endpoints(*location)
        if min(x, y, SIZE[0] - u, SIZE[1] - v) < EDGE:
            issues.append(f"edge/{ref}")
        for other, (a, b, c, d) in bodies.items():
            if max(a - u, x - c, b - v, y - d) < GAP:
                issues.append(f"overlap/{other}/{ref}")
        bodies[ref] = (x, y, u, v)
    return issues


def procurement(bom):
    cost = sum(STOCK[v]["unit_cents"] for v in bom.values())
    counts = Counter(bom.values())
    shortage = {
        v: n * LOT - STOCK[v]["stock"] for v, n in counts.items() if n * LOT > STOCK[v]["stock"]
    }
    return dict(unit_cents=cost, lot=LOT, shortage=shortage, within_budget=cost <= BUDGET)


def _require(ok, message):
    if not ok:
        raise InvalidArtifact(message)


def _point(p):
    return (
        isinstance(p, list)
        and len(p) == 2
        and all(type(i) is int and 1 <= i < m for i, m in zip(p, SIZE, strict=True))
    )


def validate(data, *, stock=VALUES):
    _require(isinstance(data, dict) and data.keys() == BLANK.keys(), "design_fields")
    nets, bom, place, lines = (data[k] for k in BLANK)
    _require(all(isinstance(k, dict) for k in (nets, bom, place)), "design_maps")
    _require(len(nets) <= MAX_PARTS and nets.keys() == bom.keys() == place.keys(), "component_set")
    for ref, ends in nets.items():
        _require(isinstance(ref, str) and re.fullmatch("[RC][1-9][0-9]?", ref), "reference")
        label = bom[ref]
        _require(isinstance(label, str) and label in stock[ref[0]], "catalogue")
        _require(
            isinstance(ends, list)
            and len(ends) == 2
            and all(n in NETS for n in ends)
            and ends[0] != ends[1],
            "endpoints",
        )
        loc = place[ref]
        _require(
            isinstance(loc, list) and len(loc) == 3 and _point(loc[:2]) and loc[2] in ("H", "V"),
            "location",
        )
        _require(_point(list(endpoints(*loc)[1])), "outside_outline")
    _require(isinstance(lines, list) and len(lines) <= MAX_LINES, "tracks")
    count = 0
    for row in lines:
        _require(isinstance(row, dict) and row.keys() == {"net", "layer", "points"}, "track_fields")
        _require(row["net"] in NETS and row["layer"] in LAYERS, "track_layer_or_net")
        pts = row["points"]
        _require(isinstance(pts, list) and len(pts) >= 2 and all(map(_point, pts)), "track_points")
        for a, b in zip(pts, pts[1:], strict=False):
            dx, dy = abs(a[0] - b[0]), abs(a[1] - b[1])
            _require((dx or dy) and (not dx or not dy or dx == dy), "track_direction")
            count += 1
    _require(count <= MAX_LINES, "segment_limit")
    return data


def decode(raw, *, stock=VALUES):
    def unique(pairs):
        _require(len(pairs) == len(dict(pairs)), "duplicate_key")
        return dict(pairs)

    _require(len(raw) <= MAX_BYTES, "too_large")
    try:
        obj = json.loads(raw, object_pairs_hook=unique)
    except InvalidArtifact:
        raise
    except (ValueError, RecursionError) as exc:
        raise InvalidArtifact("invalid_json") from exc
    return validate(obj, stock=stock)


def read(path):
    _require(not path.is_symlink() and path.is_file(), "missing_or_linked_design")
    with path.open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    return decode(raw), sha256(raw).hexdigest()


def export(brief, out):
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "requirements.json", brief.public())
    write_json(out / "design.json", BLANK)
    body = Path(__file__).with_name("instruction.md").read_text(encoding="utf8")
    (out / "instruction.md").write_text(
        f"# {brief.key}\n\n{brief.brief}\n\n" + body, encoding="utf8"
    )
