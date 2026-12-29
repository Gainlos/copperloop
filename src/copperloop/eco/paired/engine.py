"""Forward-only routing on a fresh board. Earlier routes obstruct later ones."""

from copy import copy

from shapely import LineString, Point, box, union_all

from ...board import child, children
from ...competition.engine import occupied
from ...placement.board import courtyard, footprint, move, placement_checks
from ...planning.geometry import Layout, net, pads
from ...routing.board import GAP, Scene
from ...routing.search import NoPath, Policy, solve


def frozen(order, t):
    return any(child(t, "uuid")[1] in lock.locked for lock in order.launches)


def stripped(root, order):
    return [
        root[0],
        *(
            o
            for o in root[1:]
            if str(o[0]) != "segment" or net(o) not in order.nets or frozen(order, o)
        ),
    ]


def scene_for(root, order, c, layout):
    scene = Scene(root, c, layout=layout)
    for lock in order.launches:
        if c.signal == lock.signal:
            scene.pins[lock.pin] = lock.anchor
            scene.pads[lock.pin] = Point(lock.anchor).buffer(c.width / 2)
    scene.obstacles[0].extend(("fixture", box(*s)) for s in order.slots)
    return scene


def check_placement(root, order, layout):
    problems = {k: v for k, v in placement_checks(root, order.placement).items() if v}
    for ref in order.placement.refs:
        fp = footprint(root, ref)
        for i, slot in enumerate(order.slots):
            if courtyard(fp).intersects(box(*slot)):
                problems.setdefault("fixture", []).append([ref, i + 1])
        for pad, _, shape, _ in pads(fp):
            for kind, name, g in layout.objects["F.Cu"]:
                if name != net(pad) and g.distance(shape) < GAP - 1e-6:
                    key = [ref, kind, name]
                    hits = problems.setdefault("pad_clearance", [])
                    if key not in hits:
                        hits.append(key)
    return problems


def prepare(root, order, p):
    candidate = move(stripped(root, order), order.placement, order.plan(p))
    layout = Layout(candidate)
    problems = check_placement(candidate, order, layout)
    unchanged = [
        ref for ref, step in zip(order.placement.refs, (p.a, p.b), strict=True) if step == [0, 0]
    ]
    if unchanged:
        problems["unmoved"] = unchanged
    return candidate, layout, problems


def route(root, order, p):
    candidate, layout, problems = prepare(root, order, p)
    if problems:
        return None, dict(stage="placement", problems=problems)
    taken = {}
    for i in p.order:
        c = order.routes[i - 1]
        base = scene_for(candidate, order, c, layout)
        scene = copy(base)
        scene.obstacles = [[*base.obstacles[0], *(("track", g) for g in taken.values())]]
        policy = Policy(order=sorted(scene.pins))
        try:
            track = solve(scene, policy)
        except NoPath:
            try:
                solo = occupied(solve(base, policy), c.width)
                blockers = [j for j, g in taken.items() if g.distance(solo) < GAP - 1e-6]
            except NoPath:
                blockers = []
            return None, dict(stage="routing", failed_net=i, blocking_indices=blockers)
        track.append_to(candidate, c)
        taken[i] = occupied(track, c.width)
    return candidate, None


def observe(root, order):
    layout = Layout(root)
    scene = [scene_for(root, order, c, layout) for c in order.routes]
    return dict(
        order=order.public(),
        bodies=[list(courtyard(footprint(root, r)).bounds) for r in order.placement.refs],
        pins=[{n: list(pt) for n, pt in s.pins.items()} for s in scene],
        fixed_length_mm=[
            round(
                sum(
                    union_all(
                        [
                            LineString([child(t, "start")[1:], child(t, "end")[1:]])
                            for t in children(root, "segment")
                            if frozen(order, t) and net(t) == name and child(t, "layer")[1] == side
                        ]
                    ).length
                    for side in ("F.Cu", "B.Cu")
                ),
                6,
            )
            for name in order.nets
        ],
    )
