"""Native, artifact-only verification for fixed-placement repair tasks."""

import math
from dataclasses import dataclass
from itertools import pairwise
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from pydantic import BaseModel, ConfigDict, Field, FiniteFloat
from sexpdata import Symbol, dumps
from shapely import LineString, MultiLineString, box, line_merge, union_all

from ..board import child, children, read_board, refill
from ..eco.paired.aspect import ASPECTS
from ..eco.paired.orders import Proposal
from ..eco.paired.planner import measure
from ..eco.paired.runner import export
from ..eco.paired.verifier import grade as eco_grade
from ..planning.geometry import net, pads
from ..real.dataset import error_counts
from ..real.edit import fill
from ..real.sources import copy_rules
from ..return_path.geometry import EPS, coordinates, reference
from ..return_path.transfer import GROUND_PINS, observe, sheet
from ..routing.grade import protected

E14 = ASPECTS["E14-48-BX"]


class Route(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    waypoints: list[list[FiniteFloat]] = Field(max_length=10)

    def path(self, ends):
        if any(len(p) != 2 or any(abs(n) > 1e4 for n in p) for p in self.waypoints):
            raise ValueError("Expected XY pairs in mm")
        return [ends[0], *coordinates(self.waypoints), ends[1]]


def tracks(root, name):
    return [s for s in children(root, "segment") if net(s) == name]


def unchanged(root, name):
    return protected(
        [root[0], *(o for o in root[1:] if str(o[0]) != "segment" or net(o) != name)], ()
    )


def path_for(root, name):
    items = tracks(root, name)
    if not items or len(items) > 20:
        return None
    edges = [[child(o, key)[1:] for key in ("start", "end")] for o in items]
    if any(a == b for a, b in edges):
        return None
    path = line_merge(MultiLineString(edges))
    if (
        path.geom_type != "LineString"
        or path.is_ring
        or not path.is_simple
        or len(path.coords) != len(items) + 1
    ):
        return None
    return path


def reference_plane(root, ground, anchors):
    full = union_all([fill(z, "B.Cu") for z in children(root, "zone") if net(z) == ground])
    return reference(full, anchors)


def landings(root, name):
    return [
        (point, shape)
        for fp in children(root, "footprint")
        for p, point, shape, sides in pads(fp)
        if net(p) == name and sides == ["F.Cu"]
    ]


def bend_count(points):
    vectors = [(u - x, v - y) for (x, y), (u, v) in pairwise(points)]
    return sum(abs(a * d - b * c) > 1e-9 for (a, b), (c, d) in pairwise(vectors))


@dataclass
class Board:
    spec: dict
    start: Path
    root: list
    plane: object
    mask: object
    original: Path | None = None


def bind(spec, start, original=None):
    root = read_board(start)
    signal = spec["signal"]
    lands = landings(root, signal)
    plane = reference_plane(root, spec["ground"], spec["anchors"])
    if (
        len(lands) != 2
        or plane.is_empty
        or not all(tuple(p) in [xy for xy, _ in lands] for p in spec["ends"])
    ):
        raise ValueError("Wrong terminals or ground anchors")
    if original and not sheet(read_board(original)).equals(plane):
        raise ValueError("ECO changed the source ground plane")
    return Board(spec, start, root, plane, union_all([g for _, g in lands]), original)


def thermostat(folder, cache):
    folder.mkdir(parents=True, exist_ok=True)
    before, _ = export(folder / "source", E14, cache)
    trial = measure(
        read_board(before),
        before,
        E14,
        folder / "start",
        Proposal(a=[0, -4], b=[0, -4], order=[4, 1, 2, 3]),
    )
    if not trial["grade"] or not trial["grade"]["passed"]:
        raise ValueError("Original E14 changes must still pass ECO")
    spec = dict(
        task="E14",
        project="thermo",
        split="development",
        signal="/OPTO_A",
        ground="/GND",
        anchors=[list(p) for p in GROUND_PINS],
        ends=[[108.24, 125.425], [108.235, 128.73]],
        width_mm=0.25,
        window=[106.5, 124.5, 110, 130],
        gap_limit_mm=1.0,
        length_limit_mm=5.5,
        fixtures=[list(E14.slots[0])],
    )
    return bind(spec, folder / "start/after.kicad_pcb", before)


def write_route(root, spec, points, dest):
    name = spec["signal"]
    result = [root[0], *(o for o in root[1:] if str(o[0]) != "segment" or net(o) != name)]
    for i, (a, b) in enumerate(pairwise(points)):
        uid = str(uuid5(NAMESPACE_URL, f"copperloop/{name}/{i}"))
        result.append(
            [
                Symbol("segment"),
                [Symbol("start"), *a],
                [Symbol("end"), *b],
                [Symbol("width"), spec["width_mm"]],
                [Symbol("layer"), "F.Cu"],
                [Symbol("net"), name],
                [Symbol("uuid"), uid],
            ]
        )
    dest.write_text(dumps(result) + "\n", encoding="utf-8")


def evaluate(board, submitted, folder):
    """Only the selected front segments may differ. Always take rules from the host."""
    spec = board.spec
    name = spec["signal"]
    fixed = unchanged(board.root, name)
    if submitted.stat().st_size > 2 * board.start.stat().st_size + 32768:
        raise ValueError("Submission exceeds board envelope")
    raw = read_board(submitted)
    if unchanged(raw, name) != fixed:
        raise ValueError("Protected object changed")
    folder.mkdir(parents=True, exist_ok=True)
    after = folder / "after.kicad_pcb"
    if after.exists():
        raise ValueError("Use a fresh trial directory")
    if board.original is not None:
        eco = eco_grade(E14, board.original, submitted, folder)
        errors, opens = eco["errors"], eco["opens"]
        checks = dict(eco=eco["passed"], **eco["checks"])
    else:
        after.write_bytes(submitted.read_bytes())
        copy_rules(board.start, after)
        drc = refill(after)
        errors, opens = error_counts(drc)
        checks = dict(
            drc=not errors,
            connected=not opens,
            no_dangling=not any(
                v["type"] in ("track_dangling", "via_dangling") and not v.get("excluded")
                for v in drc["violations"]
            ),
        )
    root = read_board(after)
    checks["locked"] = unchanged(root, name) == fixed
    plane = reference_plane(root, spec["ground"], spec["anchors"])
    checks["reference"] = not plane.is_empty and plane.equals(board.plane)
    path = path_for(root, name)
    ends = spec["ends"]
    checks["chain"] = path is not None and {path.coords[0], path.coords[-1]} == set(
        map(tuple, ends)
    )
    points = []
    metrics = None
    if checks["chain"]:
        points = coordinates(path.coords)
        if points[0] != ends[0]:
            points.reverse()
        checks["spec"] = all(
            child(t, "layer")[1] == "F.Cu" and child(t, "width")[1] == spec["width_mm"]
            for t in tracks(root, name)
        )
        checks["window"] = box(*spec["window"]).covers(path)
        checks["angles"] = all(
            min(abs(x - u), abs(y - v)) < EPS or abs(abs(x - u) - abs(y - v)) < EPS
            for (x, y), (u, v) in pairwise(points)
        )
        checks["route_length"] = path.length <= spec["length_limit_mm"] + EPS
        exposed = path.difference(board.mask)
        if checks["reference"] and exposed.length > EPS:
            gap = exposed.difference(plane).length
            metrics = dict(
                length_mm=round(path.length, 6),
                bends=bend_count(points),
                gap_mm=round(gap, 6),
                exposed_mm=round(exposed.length, 6),
                supported_pct=round(100 * (1 - gap / exposed.length), 4),
            )
            if board.original and checks["window"]:
                other = observe(root, plane)
                checks["other_signal"] = other["/K7R"]["gap_mm"] <= EPS
                checks["agreement"] = math.isclose(
                    metrics["gap_mm"], other[name]["gap_mm"], abs_tol=EPS
                )
    if not checks["chain"]:
        outcome = "topology"
    elif not checks["reference"]:
        outcome = "no_ground"
    elif not all(checks.values()):
        outcome = "base_failed"
    elif metrics is None:
        outcome = "unmeasurable"
    elif metrics["gap_mm"] > spec["gap_limit_mm"] + EPS:
        outcome = "projection"
    else:
        outcome = "passed"
    return dict(
        passed=outcome == "passed",
        outcome=outcome,
        checks=checks,
        errors=errors,
        opens=opens,
        points=points,
        metrics=metrics,
    )


def submit(board, waypoints, folder):
    folder.mkdir(parents=True)
    try:
        points = Route(waypoints=waypoints).path(board.spec["ends"])
        if len(set(map(tuple, points))) != len(points) or not box(*board.spec["window"]).covers(
            LineString(points)
        ):
            raise ValueError("duplicate or outside")
    except ValueError:
        return dict(passed=False, outcome="invalid", points=[], metrics=None)
    candidate = folder / "submission.kicad_pcb"
    write_route(board.root, board.spec, points, candidate)
    copy_rules(board.start, candidate)
    return evaluate(board, candidate, folder)
