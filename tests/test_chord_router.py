"""Independent geometry and connectivity checks for a nine-key test panel."""

from collections import defaultdict
from copy import deepcopy
from itertools import combinations, pairwise
from random import Random

import pytest

from copperloop.chord import router


def fixture(slots=tuple(range(9)), diodes=()):
    nets = {f"{'R' if i < 3 else 'C'}{i % 3}": [[6 + 2 * i, 5]] for i in range(6)}
    for k, s in enumerate(slots):
        x, y = 18 + 22 * (k % 3), 18 + 16 * (k // 3)
        nets[f"R{s // 3}"].append([x - 2, y])
        if k in diodes:
            nets[f"D{k}"] = [[x + 2, y], [x + 4, y]]
            nets[f"C{s % 3}"].append([x + 10, y])
        else:
            nets[f"C{s % 3}"].append([x + 2, y])
    return nets


def random_inputs(n):
    rng = Random(19)
    for i in range(n):
        yield fixture(rng.sample(range(9), 9), rng.sample(range(9), i % 3))


def check(nets, result):
    """Expand every segment into grid steps, including intermediate junctions."""
    assert set(result) == {"tracks", "vias"}
    layers = ("F.Cu", "B.Cu")
    pads = {(x, y): net for net, points in nets.items() for x, y in points}
    vias = {}
    owners = {}
    graph = defaultdict(set)

    def gap(pt, p):
        return 127**2 * ((pt[0] - p[0]) ** 2 + (pt[1] - p[1]) ** 2)

    def place(point, layer, net, radius):
        assert net in nets and layer in layers
        assert all(type(x) is int for x in point)
        x, y = point
        assert min(x, 76 - x, y, 60 - y) * 127 >= radius + 50
        node = (layer, x, y)
        assert owners.setdefault(node, net) == net
        return node

    def join(a, b):
        graph[a].add(b)
        graph[b].add(a)

    for net, x, y in result["vias"]:
        pt = (x, y)
        assert pt not in vias and all(gap(pt, p) >= 155**2 for p in pads)
        assert all(gap(pt, p) >= 105**2 for p in vias)
        vias[pt] = net
    for positions, radius in ((pads, 90), (vias, 40)):
        for point, net in positions.items():
            join(*(place(point, layer, net, radius) for layer in layers))

    for net, layer, x1, y1, x2, y2 in result["tracks"]:
        assert (x1 == x2) != (y1 == y2)
        length = abs(x1 - x2) + abs(y1 - y2)
        dx, dy = (x2 - x1) // length, (y2 - y1) // length
        points = []
        for i in range(length + 1):
            pt = x1 + dx * i, y1 + dy * i
            points.append(place(pt, layer, net, 15))
            assert all(gap(pt, p) >= 130**2 for p, other in pads.items() if other != net)
        for a, b in pairwise(points):
            join(a, b)

    for x, y in vias:
        assert all(len(graph[layer, x, y]) >= 2 for layer in layers)
    for net, pins in nets.items():
        queue = [(layers[0], *pins[0])]
        seen = set(queue)
        while queue:
            for neighbor in graph[queue.pop()] - seen:
                seen.add(neighbor)
                queue.append(neighbor)
        assert seen == {node for node, owner in owners.items() if owner == net}


def swap(i, j):
    seq = list(range(9))
    seq[i], seq[j] = seq[j], seq[i]
    return seq


@pytest.mark.parametrize("slots", [list(range(9)), swap(2, 4), swap(2, 3)])
@pytest.mark.parametrize("diodes", [(), (2,), (0, 8), (1, 4)])
def test_panel(slots, diodes):
    nets = fixture(slots, diodes)
    original = deepcopy(nets)
    check(nets, router.route(nets))
    assert original == nets


def test_deterministic_under_reordered_nets_and_pads():
    nets = fixture(swap(2, 3), (2, 5))
    assert router.route(nets) == router.route(
        {net: pads[::-1] for net, pads in reversed(nets.items())}
    )


def test_random_assignments():
    for nets in random_inputs(18):
        check(nets, router.route(nets))


@pytest.mark.parametrize(
    "points",
    [
        [[1, 4], [5, 5]],
        [[2, 3], [3, 3]],
        [[3, 3], [4, 4]],
        [[10, 2], [10, 2]],
        [[2.0, 3], [6, 7]],
        [[True, 4], [6, 10]],
    ],
)
def test_invalid_pads(points):
    with pytest.raises(ValueError):
        router.route({"R0": points})


def test_escape_routes_every_supported_diode_placement(monkeypatch):
    """Force the backup strategy. Trunk identities do not constrain breakout positions."""
    monkeypatch.setattr(router, "_attempt", lambda *_: None)
    rng = Random(501)
    for count in range(3):
        for positions in combinations(range(9), count):
            nets = fixture(rng.sample(range(9), 9), positions)
            check(nets, router.route(nets))


def test_same_layer_crossings_and_adjacent_drills_are_detected():
    crossed = {"R0": [[2, 4], [6, 4]], "C0": [[4, 2], [4, 6]]}
    plan = {"tracks": [["R0", "F.Cu", 2, 4, 6, 4], ["C0", "F.Cu", 4, 2, 4, 6]], "vias": []}
    with pytest.raises(AssertionError):
        check(crossed, plan)
    plan["tracks"][1][1] = "B.Cu"
    check(crossed, plan)
    plan["vias"] = [["R0", 3, 4]]
    with pytest.raises(AssertionError):
        check(crossed, plan)
