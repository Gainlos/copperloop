"""Small, explicit KiCad adapter. All dimensions are in millimetres."""

from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, ConfigDict, Field
from sexpdata import Symbol, dumps, loads
from shapely import Polygon, box, union_all


class Pour(BaseModel):
    """Absolute intent independent of the agent's answer."""

    model_config = ConfigDict(frozen=True, extra="forbid", allow_inf_nan=False)
    layer: Literal["F.Cu", "B.Cu"] = "F.Cu"
    net: Literal["GND"] = "GND"
    inset_mm: float = Field(default=1, ge=0.5, le=5)
    clearance_mm: float = Field(default=0.30, ge=0.2, le=1)


def children(node, name):
    tag = Symbol(name)
    return [v for v in node[1:] if isinstance(v, list) and v and v[0] == tag]


def child(node, name):
    found = children(node, name)
    if len(found) != 1:
        raise ValueError(f"Expected one {name}, got {len(found)}")
    return found[0]


def read_board(path: Path):
    root = loads(path.read_text(encoding="utf-8"))
    if not isinstance(root, list) or not root or root[0] != Symbol("kicad_pcb"):
        raise ValueError("Expected a KiCad PCB")
    return root


def outline(root):
    shapes = [
        obj
        for obj in root[1:]
        if isinstance(obj, list)
        and obj
        and str(obj[0]).startswith("gr_")
        and children(obj, "layer")
        and child(obj, "layer")[1] == "Edge.Cuts"
    ]
    if len(shapes) != 1 or shapes[0][0] != Symbol("gr_rect"):
        raise ValueError("This demo supports one rectangular gr_rect on Edge.Cuts only")
    rect = shapes[0]
    a, b = child(rect, "start")[1:], child(rect, "end")[1:]
    area = box(*a, *b)
    if not area.is_valid or area.is_empty:
        raise ValueError("Invalid board outline")
    return area


def inspect_board(path: Path):
    """Read the CLI-normalized KiCad 10 board, where each pad has its net name."""
    root = read_board(path)
    pads = [p for fp in children(root, "footprint") for p in children(fp, "pad")]
    nets = sorted({child(p, "net")[1] for p in pads if children(p, "net")})
    if "GND" not in nets:
        raise ValueError("Expected a pad on GND")
    if children(root, "zone"):
        raise ValueError("Start with a zone-free board. Existing zones are not edited.")
    # A routing-density cue for choosing a side before the first refill.
    # Width times length double-counts intersections and is not actual fill.
    tracks = {"F.Cu": 0.0, "B.Cu": 0.0}
    for seg in children(root, "segment"):
        layer = child(seg, "layer")[1]
        if layer in tracks and child(seg, "net")[1] != "GND":
            length = math.dist(child(seg, "start")[1:], child(seg, "end")[1:])
            tracks[layer] += length * child(seg, "width")[1]
    return {
        "bounds_mm": outline(root).bounds,
        "nets": nets,
        "pad_count": len(pads),
        "non_ground_track_area_estimate_mm2": {k: round(v, 2) for k, v in tracks.items()},
    }


def target_rect(root, plan: Pour):
    x1, y1, x2, y2 = outline(root).bounds
    d = plan.inset_mm
    if min(x2 - x1, y2 - y1) <= 2 * d:
        raise ValueError("Inset leaves no copper area")
    return box(x1 + d, y1 + d, x2 - d, y2 - d)


def write_candidate(source: Path, dest: Path, plan: Pour):
    """Append a single zone. Do not round-trip existing KiCad objects through a serializer."""
    inspect_board(source)
    rect = target_rect(read_board(source), plan)
    points = " ".join(f"(xy {x:.6f} {y:.6f})" for x, y in list(rect.exterior.coords)[:-1])
    text = source.read_text(encoding="utf-8").rstrip()
    if not text.endswith(")"):
        raise ValueError("Expected PCB closing delimiter")
    zone = f"""
  (zone (net "{plan.net}") (layer "{plan.layer}") (uuid "{uuid4()}")
    (hatch edge 0.5)
    (connect_pads yes (clearance {plan.clearance_mm:.6f}))
    (min_thickness 0.25)
    (fill yes (thermal_gap 0.4) (thermal_bridge_width 0.4))
    (polygon (pts {points})))
)
"""
    with dest.open("x", encoding="utf-8") as f:
        f.write(text[:-1] + zone)


def polygon(node):
    xy = children(child(node, "pts"), "xy")
    # KiCad may join the outer boundary to cutouts with zero-width bridges.
    return Polygon([(p[1], p[2]) for p in xy]).buffer(0)


def routing(root):
    """Compare normalized tracks, arcs and vias irrespective of their file order."""
    return sorted(dumps(item) for tag in ("segment", "arc", "via") for item in children(root, tag))


def grade(
    board: Path,
    expected: Pour,
    target,
    drc: dict,
    *,
    min_coverage: float = 80,
    original: Path | None = None,
) -> dict:
    """Trust actual refilled geometry and DRC, never model claims or planned area."""
    root = read_board(board)
    zones = children(root, "zone")
    matching = [
        z
        for z in zones
        if child(z, "net")[1] == expected.net
        and children(z, "layer")
        and child(z, "layer")[1] == expected.layer
    ]
    fills = [
        polygon(fp)
        for z in matching
        for fp in children(z, "filled_polygon")
        if child(fp, "layer")[1] == expected.layer
    ]
    copper = union_all(fills)
    coverage = target.intersection(copper).area / target.area
    correct = False
    if len(matching) == 1:
        z = matching[0]
        clearance = child(child(z, "connect_pads"), "clearance")[1]
        correct = polygon(child(z, "polygon")).symmetric_difference(
            target
        ).area < 0.001 and math.isclose(clearance, expected.clearance_mm, abs_tol=1e-6)
    errors = sum(
        not v.get("excluded", False) and v["severity"] == "error" for v in drc["violations"]
    )
    warnings = sum(v["severity"] == "warning" for v in drc["violations"])
    unconnected = len(drc["unconnected_items"])
    checks = {
        "one_target_zone": len(zones) == len(matching) == 1,
        "boundary_and_clearance": correct,
        "minimum_coverage": coverage >= min_coverage / 100,
        "drc_clean": errors == 0 and unconnected == 0,
    }
    if original is not None:
        checks["routing_preserved"] = routing(root) == routing(read_board(original))
    return {
        "passed": all(checks.values()),
        "checks": checks,
        "coverage_pct": round(coverage * 100, 2),
        "coverage_raw_pct": coverage * 100,
        "errors": errors,
        "warnings": warnings,
        "unconnected": unconnected,
    }


def kicad(*args, cwd: Path) -> str:
    cli = shutil.which("kicad-cli")
    if not cli:
        raise RuntimeError("KiCad CLI 10 is required. Add kicad-cli to PATH.")
    try:
        process = subprocess.run(
            [cli, *args], check=False, cwd=cwd, capture_output=True, text=True, timeout=60
        )
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("KiCad timed out after 60 seconds") from exc
    if process.returncode:
        raise RuntimeError(f"KiCad exited {process.returncode}: {process.stderr or process.stdout}")
    return process.stdout.strip()


def refill(board: Path) -> dict:
    drc = board.with_suffix(".drc.json")
    kicad(
        "pcb",
        "drc",
        "--refill-zones",
        "--save-board",
        "--format",
        "json",
        "-o",
        drc.name,
        board.name,
        cwd=board.parent,
    )
    return json.loads(drc.read_text(encoding="utf-8"))


def plot(board: Path, layer: str, *, full_page: bool = False, suffix: str = ".svg"):
    kicad(
        "pcb",
        "export",
        "svg",
        "--mode-single",
        "--exclude-drawing-sheet",
        "--page-size-mode",
        "1" if full_page else "2",
        "--layers",
        f"{layer},Edge.Cuts",
        "-o",
        board.with_suffix(suffix).name,
        board.name,
        cwd=board.parent,
    )
