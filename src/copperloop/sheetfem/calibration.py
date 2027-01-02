"""Crossed rectangle calibration at fixed clear span. Do not drop disconnections."""

import math

from shapely import box
from shapely.affinity import rotate

from ..sheetdc import shapes, solver
from ..transferlab.contract import need
from . import field

WIDTHS = (200, 250, 400, 1000)
ANGLES = (0, 15, 30, 45, 60, 75, 90)
STEPS = (100, 75, 50, 25)
ORIGINS = (0.25, 0.5, 0.75)


def strip(width, angle):
    # 0.6 mm-long terminals. Use identical corners in the land and sheet.
    from shapely import Polygon

    w = width / 2000
    a = box(-4.6, -w, -4, w)
    b = box(4, -w, 4.6, w)
    cover = Polygon(
        [(-4.6, -w), (-4, -w), (4, -w), (4.6, -w), (4.6, w), (4, w), (-4, w), (-4.6, w)]
    )
    card = shapes.Card({"F.Cu": (0.0175, 0.035)})
    metal = card.metal["strip"]
    metal.pads = {
        name: rotate(poly, angle, origin=(0, 0)) for name, poly in zip("AB", (a, b), strict=True)
    }
    metal.films["F.Cu"] = rotate(cover, angle, origin=(0, 0))
    return card


def schedule():
    for width in WIDTHS:
        for angle in ANGLES:
            for pitch in STEPS:
                for origin in ORIGINS:
                    yield width, angle, pitch, origin


def check_one(width, angle, pitch, origin):
    card = strip(width, angle)
    row = {}
    for code, method in (("grid", solver), ("fem", field)):
        try:
            result = method.solve(card, "strip", ("A", "B"), pitch, origin, False)
            row[code] = dict(
                mohm=result["mv"]["A"], nodes=result["nodes"], residual_na=result["kcl_na"]
            )
        except ValueError as e:
            row[code] = dict(issue=str(e))
    return dict(um=width, angle=angle, step=pitch, phase=origin, **row)


def summarize(rows):
    need(len(rows) == len(list(schedule())), "count")
    errors = {"grid": [], "fem": []}
    for r, args in zip(rows, schedule(), strict=True):
        need(tuple(r[k] for k in ("um", "angle", "step", "phase")) == args, "order")
        target = 0.0175 * 8 / (0.035 * (r["um"] / 1000))
        for method in errors:
            result = r[method]
            if "issue" not in result:
                need(
                    result["mohm"] > 0
                    and math.isfinite(result["mohm"])
                    and result["residual_na"] >= 0,
                    "signal",
                )
                errors[method].append(abs(result["mohm"] / target - 1) * 100)

    def group(v):
        ordered = sorted(v)
        return dict(
            measured=len(v),
            missing=len(rows) - len(v),
            within=sum(x <= 0.1 for x in v),
            over_five=sum(x > 5 for x in v),
            median_abs_pct=round((ordered[(len(v) - 1) // 2] + ordered[len(v) // 2]) / 2, 7)
            if v
            else None,
            max_abs_pct=round(max(v), 7) if v else None,
        )

    return {k: group(v) for k, v in errors.items()}
