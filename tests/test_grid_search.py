import pytest
from shapely import LineString, box

from copperloop.evaluation import open_map
from copperloop.evaluation.grid_search import solve
from copperloop.return_path.geometry import rings

PAD = 0.1


def view(*, blocked=None, reference=None):
    ends = [[1, 3], [7, 3]]
    pads = rings(box(1 - PAD, 3 - PAD, 1 + PAD, 3 + PAD)) + rings(
        box(7 - PAD, 3 - PAD, 7 + PAD, 3 + PAD)
    )
    return dict(
        brief=dict(
            ends=ends,
            window=[0, 0, 8, 6],
            length_limit_mm=12.0,
            gap_limit_mm=0.1,
            width_mm=0.2,
            pads=pads,
            start=[p[:] for p in ends],
        ),
        reference=rings(box(0, 0, 8, 6)) if reference is None else reference,
        blocked=rings(box(3, 2, 5, 4)) if blocked is None else blocked,
    )


def path_of(v, waypoints):
    a, z = v["brief"]["ends"]
    return LineString([a, *waypoints, z])


def test_solve_is_deterministic_and_avoids_blocked():
    v = view()
    waypoints = solve(v, legacy=False)
    assert waypoints == solve(v)
    assert isinstance(waypoints, list) and 0 < len(waypoints) < 11
    a, z = v["brief"]["ends"]
    assert all(list(p) not in (a, z) for p in waypoints)
    path = path_of(v, waypoints)
    assert path.is_simple and not path.is_ring
    assert list(path.coords)[0] == tuple(a) and list(path.coords)[-1] == tuple(z)
    x0, y0, x1, y1 = v["brief"]["window"]
    assert all(x0 <= x <= x1 and y0 <= y <= y1 for x, y in path.coords)
    assert open_map.interior_length(path, v["blocked"]) == pytest.approx(0.0, abs=1e-6)
    assert 6.0 < path.length <= v["brief"]["length_limit_mm"]


def test_solve_detours_around_reference_cutout():
    hole = box(3, 2, 5, 4)
    v = view(reference=rings(box(0, 0, 8, 6).difference(hole)), blocked=[])
    waypoints = solve(v)
    assert len(waypoints) < 11
    path = path_of(v, waypoints)
    assert path.is_simple
    assert open_map.interior_length(path, rings(hole)) == pytest.approx(0.0, abs=1e-6)
    assert path.length <= v["brief"]["length_limit_mm"]


def test_easy_straight_wire_stays_straight():
    v = view(blocked=[])
    waypoints = solve(v)
    assert len(waypoints) < 11
    path = path_of(v, waypoints)
    assert all(y == pytest.approx(3.0) for _, y in path.coords)
    assert path.length == pytest.approx(6.0)
