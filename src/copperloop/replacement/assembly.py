"""Connect an untrusted production manifest to the original checked KiCad lands."""

import csv
import io
from hashlib import sha256
from itertools import product

from shapely import box

from ..board import child, children, read_board
from ..functional.fixture import InvalidArtifact
from ..indicator import physical
from ..indicator.spec import SIGNAL, D, R
from ..suite.pack import require
from . import spec

FILES = {"bom.csv": "quantity", "placements.csv": "clockwise_deg"}


def write(root, assignments, *, mismatch=False):
    for name, last in FILES.items():
        with (root / name).open("x", encoding="ascii", newline="") as f:
            lines = csv.writer(f, lineterminator="\n")
            lines.writerow(["project", "reference", "sku", last])
            for key, (sku, angle) in assignments.items():
                is_bom = name == "bom.csv"
                if mismatch and key == "L01" and is_bom:
                    sku = "ORIG"
                lines.writerow([key, D, sku, spec.LOT if is_bom else angle])


def read(root):
    if root.is_symlink() or not root.is_dir():
        raise InvalidArtifact("missing_directory")
    hashes = {}
    manifest = {}
    for name, last in FILES.items():
        path = root / name
        if path.is_symlink() or not path.is_file() or path.stat().st_size > 4096:
            raise InvalidArtifact("missing_or_oversized_manifest")
        data = path.read_bytes()
        hashes[name] = sha256(data).hexdigest()
        try:
            lines = list(csv.reader(io.StringIO(data.decode("ascii"), newline=""), strict=True))
        except (csv.Error, UnicodeError) as exc:
            raise InvalidArtifact("malformed_csv") from exc
        if not lines or lines[0] != ["project", "reference", "sku", last]:
            raise InvalidArtifact("header")
        table = {}
        for cells in lines[1:]:
            if len(cells) != 4:
                raise InvalidArtifact("column_count")
            key, reference, sku, field = cells
            if key not in spec.BASES or key in table or reference != D or sku not in spec.CATALOG:
                raise InvalidArtifact("order_or_reference")
            if name == "bom.csv":
                if field != str(spec.LOT):
                    raise InvalidArtifact("quantity")
                table[key] = sku
            else:
                if field not in {str(a) for a in spec.ANGULAR}:
                    raise InvalidArtifact("angle")
                if manifest[key] != sku:
                    raise InvalidArtifact("unlinked_order")
                table[key] = [sku, int(field)]
        if table.keys() != spec.BASES.keys():
            raise InvalidArtifact("missing_lot")
        manifest = table
    return manifest, hashes


def pads(board):
    """Read normalized pad centres relative to the centre of the top-side footprint."""
    footprints = {
        physical._reference(fp): fp
        for fp in children(read_board(board), "footprint")
        if physical._reference(fp) in (D, R)
    }
    diode = footprints[D]
    require(child(diode, "layer")[1] == "F.Cu" and len(child(diode, "at")) == 3, "unexpected_pose")
    require(physical._pinout(diode) == {"1": "GND", "2": SIGNAL}, "changed_nets")
    lands = {}
    for pad in children(diode, "pad"):
        require(
            str(pad[3]) == "roundrect" and "F.Cu" in child(pad, "layers")[1:], "unexpected_land"
        )
        w, h = child(pad, "size")[1:]
        radius = min(w, h) * child(pad, "roundrect_rratio")[1]
        # The entire square, corners included, must lie in the rounded pad.
        gap_x = max(0, spec.LAND_CORE / 2000 - w / 2 + radius)
        gap_y = max(0, spec.LAND_CORE / 2000 - h / 2 + radius)
        require(gap_x**2 + gap_y**2 <= radius**2, "land_core")
        lands[child(pad, "net")[1]] = [round(x * 1000) for x in child(pad, "at")[1:]]
    return lands


def expected(key):
    from ..indicator.spec import DIRECTIONS

    axis = DIRECTIONS[spec.BASES[key]["patch"]["place"][D][2]]
    return {"GND": [1000 * v for v in axis], SIGNAL: [-1000 * v for v in axis]}


def _overlap(distance, span):
    # Twice the minimum intersection length, over continuous ± placement errors.
    return max(
        0,
        min(
            2 * span,
            2 * spec.LAND_CORE,
            span + spec.LAND_CORE - 2 * (abs(distance) + spec.PLACEMENT),
        ),
    )


def _check(x, y, w, h):
    # Independent polygon intersection at every extremal displacement.
    q = spec.LAND_CORE / 2
    core = box(-q, -q, q, q)
    return min(
        core.intersection(box(x + i - w / 2, y + j - h / 2, x + i + w / 2, y + j + h / 2)).area
        for i, j in product((-spec.PLACEMENT, spec.PLACEMENT), repeat=2)
    )


def fit(lands, part, angle, *, crosscheck=False):
    dx, dy = spec.ANGULAR[angle]
    w, h = part.contact_length, part.contact_width
    if dy:
        w, h = h, w
    x = dx * part.cathode_side * part.spacing // 2
    y = dy * part.cathode_side * part.spacing // 2

    def fraction(ax, ay, name):
        u, v = lands[name]
        area4 = _overlap(ax - u, w) * _overlap(ay - v, h)
        if crosscheck:
            require(area4 == 4 * _check(ax - u, ay - v, w, h), "geometry_disagreement")
        return area4 / (4 * w * h)

    forward = min(fraction(x, y, "GND"), fraction(-x, -y, SIGNAL))
    reverse = min(fraction(-x, -y, "GND"), fraction(x, y, SIGNAL))
    best = max(forward, reverse)
    return dict(min_fraction=best, landed=best * 100 >= spec.COVERAGE, reverse=reverse > forward)
