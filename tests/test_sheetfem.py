"""Independent sanity checks for fitted boundaries, material continuity and audit."""

import math
from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest
from shapely import Point, box

from copperloop.sheetdc import shapes
from copperloop.sheetfem import audit, calibration, field, triangles

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v77"


@pytest.mark.parametrize("angle", calibration.ANGLES)
@pytest.mark.parametrize("um", [200, 250, 1000])
def test_uniform_potential(um, angle):
    item = calibration.check_one(um, angle, 75, 0.5)
    assert item["fem"]["mohm"] == pytest.approx(4000 / um, rel=0.0001)
    assert item["fem"]["residual_na"] < 1.0
    if um == 200 and angle == 45:
        assert item["grid"]["mohm"] == pytest.approx(38.0)


def test_circular_cutout_and_floating_patch():
    a, b = box(0, 0, 1, 2), box(9, 0, 10, 2)

    def solve(film):
        part, n, s = field.plane(film, {0: a, 1: b}, 0.19, 0.25, 0.035, 2)
        v = field.potentials(n + 2, [part], dict(A=0, B=1))
        assert s["error"] < 1e-8 and s["min_double_area"] > 0
        return v

    plate = box(0, 0, 10, 2)
    assert solve(plate)["mv"]["A"] == pytest.approx(2.0)
    hole = plate.difference(Point(5, 1).buffer(0.73))
    assert solve(hole)["mv"]["A"] > 2.1
    extra = solve(hole.union(box(6, 4, 7, 5)))
    assert extra["islands"] == 1 and extra["mv"]["A"] == pytest.approx(solve(hole)["mv"]["A"])
    with pytest.raises(ValueError, match="open_port"):
        solve(plate.difference(box(4, 0, 4.002, 2)))


def test_interlayer_path():
    card = shapes.Card({"F.Cu": (0.0175, 0.035), "In1.Cu": (0.34, 0.018), "B.Cu": (1.5825, 0.035)})
    metal = card.metal["rail"]
    film = Point(0, 0).buffer(0.65)
    metal.films = dict.fromkeys(card.planes, film)
    metal.holes = [shapes.Bore((0, 0), 0.45, 1.30)]
    for plate in (0.01, 0.025):
        n, blocks, _, _ = field.assemble(card, "rail", [], 200, 0.5, False, plating=plate)
        v = field.potentials(n, blocks, dict(a=0, b=2, test=1))
        assert v["mv"]["a"] == pytest.approx(1.565 * 0.0175 / (math.pi * 0.45 * plate))
        assert v["mv"]["test"] == pytest.approx((1.5825 - 0.34) * 0.0175 / (math.pi * 0.45 * plate))


def test_reject_touching_terminals():
    with pytest.raises(ValueError, match="overlap"):
        field.plane(box(0, 0, 3, 2), {0: box(0, 0, 1, 2), 1: box(1, 0, 2, 2)}, 0.15, 0.5, 0.035, 2)
    with pytest.raises(ValueError, match="contact_outside"):
        field.plane(box(0, 0, 3, 2), {0: box(0, -0.02, 1, 2)}, 0.15, 0.5, 0.035, 1)


def test_oriented_incidence():
    a = np.array([[1, 2, 3], [1, 3, 0]])
    edges = np.array([[0, 1], [1, 2], [2, 3], [3, 0]])
    assert len(triangles.inside(a, edges, 4)) == 2
    edges[2] = [3, 2]
    with pytest.raises(ValueError, match="ring"):
        triangles.inside(a, edges, 4)


def test_calibration_span():
    stored = audit.load(ROOT)
    s = stored["summary"]
    assert s["open"] == 12 and s["status"] == "numerical_checks_passed"
    assert stored["initial"]["fem"]["missing"] == 151
    assert s["calibration"]["grid"]["over_five"] == 207
    assert s["calibration"]["fem"]["within"] == 336


@pytest.mark.parametrize("key", ["cross", "stale", "area", "cache", "drop", "false_path"])
def test_failures_preserved(key):
    d = deepcopy(audit.load(ROOT)["trial"])
    target = d["boards"]
    row = target["cases"][0]["observations"][0]
    idx = row["keys"]["VOUT"]
    if key == "cross":
        row["keys"]["GND"] = idx
    if key == "stale":
        row["values"]["feed_mohm"] += 0.1
    if key == "area":
        target["cache"][idx]["layers"]["F.Cu"]["error"] = 1
    if key == "cache":
        target["cache"]["bogus"] = target["cache"][idx]
    if key == "drop":
        d["calibration"].pop()
    if key == "false_path":
        target["cases"][-1]["observations"][0]["values"] = {}
    with pytest.raises(ValueError):
        audit.aggregate(d, audit.cells.load(ROOT.parent / "v76"))
