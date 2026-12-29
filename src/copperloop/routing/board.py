"""Task definition, public observations and a deliberately narrow copper writer."""

from collections import Counter
from dataclasses import dataclass
from pathlib import Path
from uuid import NAMESPACE_URL, UUID, uuid5

from pydantic import BaseModel, ConfigDict, Field, model_validator
from sexpdata import dumps, loads
from shapely import box

from ..board import children, read_board, refill
from ..planning.geometry import SIDES, Layout, net, pads
from ..real.dataset import error_counts
from ..real.grading import signature

Point3 = tuple[float, float, int]
GAP = 0.2
VIA = 0.8
DRILL = 0.4


@dataclass(frozen=True)
class Case:
    level: str
    objective: str
    signal: str
    width: float
    window: tuple[float, float, float, float]
    # Additional task keepout on F.Cu, independent of KiCad's board rules.
    barrier: tuple[float, float, float, float] | None = None

    @property
    def sides(self):
        return SIDES if self.barrier else SIDES[:1]


@dataclass(frozen=True, kw_only=True)
class PlatedTerminalCase(Case):
    """Allow one fixed plated terminal on an otherwise front-only route."""

    terminal: str


CASES = {
    case.level: case
    for case in (
        Case("L1", "Point to point", "Net-(D4-Pad1)", 0.5, (40.5, 68, 44.5, 72.5)),
        Case("L2", "Obstacle avoidance", "BOOT0", 0.3, (36, 51, 50, 60)),
        Case("L3", "Change layers", "NRST", 0.3, (42, 41, 62, 64), (42, 53.9, 62, 54.1)),
        Case("L4", "Multi-terminal tree", "HSE_IN", 0.3, (36, 56.5, 46, 62.5)),
    )
}


def editable(obj, case):
    return str(obj[0]) in ("segment", "via") and net(obj) == case.signal


def stabilize_import(path: Path):
    """Freeze generated UUIDs on this KiCad 5 board. Its original timestamps are retained.

    KiCad assigns new random IDs on every import. Sorting by those IDs can change
    the number of overlapping violations emitted for an identical failed route.
    This fixture has no groups or references to any of these generated IDs.
    """
    root = read_board(path)
    occurrences = Counter()
    for obj in root[1:]:
        if str(obj[0]) == "footprint":
            scope = children(obj, "uuid")[0][1]
            items = [p for p in obj[1:] if isinstance(p, list)]
        else:
            scope = "board"
            items = [obj]
        for item in items:
            for uid in children(item, "uuid"):
                if UUID(uid[1]).version == 4:
                    key = f"{scope}/{signature(item, ('uuid',))}"
                    occurrences[key] += 1
                    uid[1] = str(uuid5(NAMESPACE_URL, f"copperloop/stm32/{key}/{occurrences[key]}"))
    path.write_text(dumps(root) + "\n", encoding="utf-8")
    return refill(path)


def disconnect(original: Path, dest: Path, case: Case):
    root = read_board(original)
    root[1:] = [obj for obj in root[1:] if not editable(obj, case)]
    dest.write_text(dumps(root) + "\n", encoding="utf-8")
    report = refill(dest)
    if error_counts(report) != (0, 2 if case.level == "L4" else 1):
        raise ValueError(f"{case.level}: unexpected DRC after removing target copper")
    return report


class Scene:
    """Read a front-SMD target on the damaged board."""

    def __init__(self, root, case, *, layout=None, pin_count=None):
        self.case = case
        self.pins = {}
        self.pads = {}
        for fp in children(root, "footprint"):
            ref = next(p[2] for p in children(fp, "property") if p[1] == "Reference")
            for pad, xy, geom, sides in pads(fp):
                if net(pad) == case.signal:
                    label = f"{ref}.{pad[1]}"
                    plated = isinstance(case, PlatedTerminalCase) and label == case.terminal
                    if plated and (
                        str(pad[2]) != "thru_hole" or "F.Cu" not in sides or case.barrier
                    ):
                        raise ValueError("Expected a plated terminal reachable on the front")
                    if (not plated and sides != ["F.Cu"]) or label in self.pins:
                        raise ValueError("Expected unique front SMD pins")
                    self.pins[label] = xy
                    self.pads[label] = geom
        if isinstance(case, PlatedTerminalCase) and case.terminal not in self.pins:
            raise ValueError("Missing plated terminal")
        if pin_count is None:
            pin_count = 3 if case.level == "L4" else 2
        if len(self.pins) != pin_count:
            raise ValueError("Unexpected pin count")
        layout = layout or Layout(root)
        self.outline = layout.outline
        window = box(*case.window)
        self.obstacles = [
            [
                (kind, geom)
                for kind, name, geom in layout.objects[side]
                if name != case.signal and geom.distance(window) <= 1
            ]
            for side in case.sides
        ]

    def describe(self):
        c = self.case
        return dict(
            net=c.signal,
            pins=self.pins,
            center_window_mm=c.window,
            width_mm=c.width,
            clearance_mm=GAP,
            layers=dict(enumerate(c.sides)),
            front_keepout=c.barrier,
            via_diameter_drill_mm=[VIA, DRILL] if c.barrier else None,
        )

    def nearby(self, layer: int, window: tuple[float, float, float, float]):
        if layer not in range(len(self.case.sides)) or not box(*self.case.window).covers(
            box(*window)
        ):
            raise ValueError("Select a window within the task bounds on an allowed layer")
        hits = [
            [kind, *[round(x, 4) for x in geom.bounds]]
            for kind, geom in self.obstacles[layer]
            if geom.distance(box(*window)) <= GAP + self.case.width / 2
        ]
        return dict(total=len(hits), bounds=hits[:40], truncated=len(hits) > 40)


class Route(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    paths: list[list[Point3]] = Field(min_length=1, max_length=8)

    @model_validator(mode="after")
    def check_points(self):
        if sum(map(len, self.paths)) > 128:
            raise ValueError("Use at most 128 points")
        for path in self.paths:
            if len(path) < 2:
                raise ValueError("A path needs at least two points")
            for x, y, z in path:
                if (
                    z not in (0, 1)
                    or max(abs(x), abs(y)) > 1000
                    or any(round(n, 6) != n for n in (x, y))
                ):
                    raise ValueError("Use mm coordinates with up to six decimals and layer 0 or 1")
            for a, b in zip(path, path[1:], strict=False):
                if a == b or (a[2] != b[2] and a[:2] != b[:2]):
                    raise ValueError("Change layer at identical xy only. Avoid duplicate points.")
        return self

    def edges(self):
        for path in self.paths:
            yield from zip(path, path[1:], strict=False)

    def write(self, before: Path, after: Path, c: Case):
        root = read_board(before)
        self.append_to(root, c)
        with after.open("x", encoding="utf-8") as f:
            f.write(dumps(root) + "\n")

    def append_to(self, root, c: Case):
        """Append to an in-memory board. The host commits the complete board once."""
        x, y, u, v = c.window
        for idx, (a, b) in enumerate(self.edges()):
            if any(not (x <= i <= u and y <= j <= v and k < len(c.sides)) for i, j, k in (a, b)):
                raise ValueError("Stay within the task window and permitted layers")
            if a[2] != b[2]:
                item = (
                    f'via (at {a[0]:f} {a[1]:f})(size {VIA})(drill {DRILL})(layers "F.Cu" "B.Cu")'
                )
            else:
                item = (
                    f"segment (start {a[0]:f} {a[1]:f})(end {b[0]:f} {b[1]:f})"
                    f'(width {c.width})(layer "{SIDES[a[2]]}")'
                )
            uid = uuid5(NAMESPACE_URL, f"copperloop/{c.level}/{idx}/{item}")
            root.append(loads(f'({item}(net {dumps(c.signal)})(uuid "{uid}"))'))
