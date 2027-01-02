"""External installation clearance check. Use only after verifying the submitted project."""

from itertools import pairwise

from shapely import LineString, Point, box

from ..transferlab import board
from ..transferlab.contract import JOBS, need, validate


def obstruction(job, channels):
    validate(job, channels)
    center = board.geometry(JOBS[job], channels)["placements"]["TP701"]
    x, y = center[:2]
    return [round(q, 6) for q in (x - 0.6, y - 0.6, x + 0.6, y + 0.6)]


def inspect(job, channels, bounds):
    validate(job, channels)
    region = box(*bounds)
    need(region.area > 0, "empty_region")
    scene = board.geometry(JOBS[job], channels)
    margins = {}
    for ref, (x, y, angle) in scene["placements"].items():
        if ref.startswith("TP"):
            value = Point(x, y).distance(region) - 1.25
        else:
            dx, dy = (1.48, 0.73) if angle % 180 == 0 else (0.73, 1.48)
            value = box(x - dx, y - dy, x + dx, y + dy).distance(region)
        margins[ref] = value
    for i, t in enumerate(scene["tracks"]):
        for k, pair in enumerate(pairwise(t["points"])):
            margins[f"trace_{i}_{k}"] = LineString(pair).distance(region) - board.WIRE_MM / 2
    for i, v in enumerate(scene["vias"]):
        margins[f"via_{i}"] = Point(*v["at"]).distance(region) - board.VIA_MM / 2
    return dict(
        clear=min(margins.values()) > 1e-7,
        margin_mm=round(min(margins.values()), 8),
        contacts=sorted(k for k, x in margins.items() if x <= 1e-7),
        checked=len(margins),
    )
