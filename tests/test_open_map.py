"""Open-map interior lengths exclude every obstacle boundary."""

import pytest
from shapely import LineString, box

from copperloop.evaluation.open_map import interior_length
from copperloop.return_path.geometry import restore, rings


def test_boundary_only_contact_on_shared_edge_contrasts_legacy_restore():
    left, right = box(0, 0, 1, 1), box(1, 0, 2, 1)
    line = LineString([(1, 0), (1, 1)])
    blocked = rings(left) + rings(right)
    assert line.intersection(restore(blocked)).length == pytest.approx(1.0)
    assert interior_length(line, blocked) == 0.0


@pytest.mark.parametrize(
    ("offset", "expected"),
    [(-0.00001, 1.0), (0.00001, 0.0)],
)
def test_parallel_line_just_inside_or_outside_one_shape(offset, expected):
    shape = box(0, 0, 1, 1)
    line = LineString([(-0.5, 1 + offset), (1.5, 1 + offset)])
    assert interior_length(line, rings(shape)) == pytest.approx(expected)


def test_overlapping_obstacles_count_once():
    a, b = box(0, 0, 2, 2), box(1, 0, 3, 2)
    line = LineString([(-1, 1), (4, 1)])
    assert interior_length(line, rings(a) + rings(b)) == pytest.approx(3.0)


def test_another_polygon_covers_part_of_tangent_line():
    tangent, cover = box(0, 0, 2, 1), box(0.5, 0.5, 1.5, 1.5)
    line = LineString([(0, 1), (2, 1)])
    blocked = rings(tangent) + rings(cover)
    assert interior_length(line, blocked) == pytest.approx(1.0)


def test_holes_preserve_boundary_and_remove_interior():
    shape = box(0, 0, 4, 4).difference(box(1, 1, 3, 3))
    blocked = rings(shape)
    along_hole = LineString([(1, 1), (3, 1)])
    across = LineString([(-1, 2), (5, 2)])
    assert interior_length(along_hole, blocked) == 0.0
    assert interior_length(across, blocked) == pytest.approx(2.0)


def test_point_contacts_do_not_contribute_length():
    shape = box(0, 0, 1, 1)
    blocked = rings(shape)
    corner_touch = LineString([(-1, 1), (1, -1)])
    diagonal = LineString([(-1, -1), (2, 2)])
    assert interior_length(corner_touch, blocked) == 0.0
    assert interior_length(diagonal, blocked) == pytest.approx(2**0.5)


def test_empty_map_has_zero_interior_length():
    line = LineString([(0, 0), (1, 0)])
    assert interior_length(line, []) == 0.0


def test_direction_order_and_duplicates_invariance():
    a, b = box(0, 0, 2, 2), box(1, 0, 3, 2)
    line = LineString([(-1, 1), (4, 1)])
    reverse = LineString(list(line.coords)[::-1])
    blocked = rings(a) + rings(b)
    result = interior_length(line, blocked)
    assert result == pytest.approx(3.0)
    assert interior_length(reverse, blocked) == pytest.approx(result)
    assert interior_length(line, rings(b) + rings(a)) == pytest.approx(result)
    assert interior_length(line, blocked + blocked) == pytest.approx(result)


def test_packing_cannot_seal_a_shared_boundary():
    from shapely import Point

    from copperloop.evaluation.open_map import BlockedMap, _pack

    parts = rings(box(0, 0, 1, 3)) + rings(box(1, 0, 2, 3)) + rings(box(0.8, 2, 1.2, 3))
    edge = LineString([(1, 0), (1, 3)])
    for order in [parts, list(reversed(parts))]:
        geometry = BlockedMap(_pack(order))
        assert not geometry.contains(Point(1, 1))
        assert geometry.contains(Point(1, 2.5))
        assert geometry.interior_length(edge) == pytest.approx(1)


def test_diagonal_tangency_on_kicad_grid():
    # These are collinear on the nm grid, but differ in floating-point millimetres.
    from shapely import Polygon

    obstacle = Polygon([(138.724264, 76.275736), (138.064264, 75.615736), (137, 77)])
    path = [(139.25, 76.801472), (138.6, 76.151472)]
    assert interior_length(LineString(path), rings(obstacle)) == 0
    assert interior_length(LineString([(x - 0.000001, y) for x, y in path]), rings(obstacle)) > 0.17


def test_reject_invalid_geometry_instead_of_dropping_an_obstacle():
    with pytest.raises(ValueError):
        interior_length(LineString([(0, 0), (1, 2)]), [[[(0, 0), (1, 1), (1, 0), (0, 1), (0, 0)]]])
