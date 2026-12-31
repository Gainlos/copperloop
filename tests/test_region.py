"""ROI selection for synthetic open-map views."""

import pytest
from shapely import LineString, Point, box

from copperloop.evaluation.open_map import interior_length
from copperloop.evaluation.region import default_window, select
from copperloop.return_path.geometry import restore, rings

FULL = [0, 0, 10, 10]


def make_view():
    return {
        "brief": {"window": FULL.copy(), "ends": [[1, 1], [9.8, 9.9]]},
        "reference": rings(box(0, 0, 10, 10).difference(box(8, 8, 9.5, 9.5))),
        "blocked": (
            rings(box(0, 0, 2, 4))
            + rings(box(2, 0, 4, 4))
            + rings(box(3.5, 0.5, 6, 1.5))
            + rings(box(5, 5, 9, 9).difference(box(6, 6, 8, 8)))
        ),
    }


def test_default_window_clamps_margin_to_extent():
    brief = make_view()["brief"]
    assert list(default_window(brief)) == [0.4, 0.4, 10, 10]
    inner = {**brief, "ends": [[4, 4], [6, 6]]}
    assert list(default_window(inner)) == pytest.approx([3.4, 3.4, 6.6, 6.6])


def test_full_bounds_maps_unchanged():
    view = make_view()
    selected = select(view, FULL)
    assert selected["window"] == FULL
    assert selected["reference"] == view["reference"]
    assert selected["blocked"] == view["blocked"]


@pytest.mark.parametrize(
    "bounds",
    [
        None,
        (0, 0, 10, 10),
        [0, 0, 10],
        [0, 0, 10, 10, 10],
        [True, 0, 10, 10],
        [0, 0, float("nan"), 10],
        [0, 0, float("inf"), 10],
        [-0.1, 0, 10, 10],
        [10, 0, 0, 10],
        [0, 0, 0.04, 10],
    ],
)
def test_invalid_bounds_raise_value_error(bounds):
    with pytest.raises(ValueError):
        select(make_view(), bounds)


def test_spatial_filter_edge_guard_and_shared_edge():
    roi = select(make_view(), [0, 0, 4, 4])
    blocked = roi["blocked"]
    # Far obstacle is excluded.
    assert interior_length(LineString([(5.2, 5.5), (5.2, 8.5)]), blocked) == 0
    # Cut at x=4 must not turn the clipped obstacle edge into a legal boundary.
    assert interior_length(LineString([(4, 0.8), (4, 1.2)]), blocked) == pytest.approx(0.4)
    # Two adjacent polygons still meet at a zero-length open-interior contact.
    assert interior_length(LineString([(2, 0.5), (2, 3.5)]), blocked) == 0


def test_preserves_holes_in_blocked_and_reference():
    roi = select(make_view(), [4.5, 4.5, 9.5, 9.5])
    blocked = roi["blocked"]
    assert interior_length(LineString([(7, 7), (7.5, 7)]), blocked) == 0
    assert interior_length(LineString([(5.5, 7), (8.5, 7)]), blocked) == pytest.approx(1.0)
    reference = restore(roi["reference"])
    assert reference.covers(Point(5, 5))
    assert not reference.covers(Point(8.75, 8.75))
