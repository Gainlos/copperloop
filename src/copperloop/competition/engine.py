"""Shared sequential solver. The only policy decisions are priority and rip-up scope."""

from copy import copy
from dataclasses import dataclass
from math import dist

from shapely import LineString, box, union_all

from ..planning.geometry import Layout
from ..routing.board import GAP, Case, Route, Scene
from ..routing.search import NoPath, Policy, solve

Rect = tuple[float, float, float, float]
LIMIT = 3
STEP = 0.2


@dataclass(frozen=True)
class Group:
    id: str
    signals: tuple[str, ...]
    window: Rect
    keepouts: tuple[Rect, ...]

    def case(self, signal):
        if signal not in self.signals:
            raise ValueError("Unknown signal")
        width = 0.261112 if signal.startswith("USB_") else 0.3
        return Case(f"{self.id}.{signal}", "Shared channel", signal, width, self.window)


GROUPS = {
    g.id: g
    for g in (
        Group(
            "M1", ("SWCLK", "SWO"), (49, 41, 65, 59), ((49, 49, 56.95, 49.2), (60.35, 49, 65, 49.2))
        ),
        Group(
            "M2",
            ("SWCLK", "SWDIO"),
            (52, 41, 66, 61),
            ((52, 49, 58.7, 49.2), (61.85, 49, 66, 49.2)),
        ),
        Group(
            "M3",
            ("USB_D+", "USB_D-"),
            (54, 50, 76, 63),
            ((71, 50, 71.2, 51.85), (71, 53.5, 71.2, 63)),
        ),
        Group(
            "M4",
            ("SWCLK", "SWDIO", "SWO"),
            (49, 41, 66, 61),
            ((49, 49, 56.95, 49.2), (61.85, 49, 66, 49.2)),
        ),
        Group(
            "M5",
            ("SWCLK", "SWDIO", "USB_D+", "USB_D-"),
            (52, 41, 76, 63),
            (
                (52, 49, 58.7, 49.2),
                (61.85, 49, 76, 49.2),
                (71, 41, 71.2, 51.85),
                (71, 53.5, 71.2, 63),
            ),
        ),
    )
}


def scenes(root, group):
    layout = Layout(root)
    result = {}
    for name in group.signals:
        scene = Scene(root, group.case(name), layout=layout)
        scene.obstacles[0].extend(("keepout", box(*r)) for r in group.keepouts)
        result[name] = scene
    return result


def occupied(route: Route, width):
    return union_all([LineString([a[:2], b[:2]]).buffer(width / 2) for a, b in route.edges()])


def validate_order(signals, order, routed):
    if not order or len(set(order)) != len(order) or not set(order) <= set(signals):
        raise ValueError("Supply target names only, without repeats")
    missing = set(signals) - set(routed) - set(order)
    if missing:
        raise ValueError(f"Include all unresolved nets: {sorted(missing)}")


class Router:
    """A successful net immediately blocks space. Unmentioned routes stay in place."""

    def __init__(self, root, group):
        self.group = group
        self.scenes = scenes(root, group)
        self.routes = {}
        self.history = []

    def describe(self):
        targets = {
            k: dict(pins=s.pins, width=s.case.width, span_mm=round(dist(*s.pins.values()), 4))
            for k, s in self.scenes.items()
        }
        return dict(
            targets=targets,
            window=self.group.window,
            keepouts=self.group.keepouts,
            clearance_mm=GAP,
            grid_mm=STEP,
            layer="F.Cu",
            rounds=LIMIT,
        )

    def solve_net(self, name, taken):
        scene = copy(self.scenes[name])
        scene.obstacles = [[*scene.obstacles[0], *(("track", g) for g in taken.values())]]
        return solve(scene, Policy(order=list(scene.pins), step_mm=STEP))

    def submit(self, order):
        validate_order(self.group.signals, order, self.routes)
        if len(self.history) >= LIMIT:
            raise ValueError("Submission budget exhausted")
        if order in self.history:
            raise ValueError("Change the order or the set of nets to rip up")
        kept = {n: r for n, r in self.routes.items() if n not in order}
        taken = {n: occupied(r, self.group.case(n).width) for n, r in kept.items()}
        routes = kept.copy()
        conflicts = {}
        for name in order:
            width = self.group.case(name).width
            try:
                route = self.solve_net(name, taken)
            except NoPath:
                # These tracks obstruct the solo shortest path. Other detours may exist.
                solo = occupied(self.solve_net(name, {}), width)
                conflicts[name] = [k for k, g in taken.items() if g.distance(solo) < GAP - 1e-6]
                continue
            routes[name] = route
            taken[name] = occupied(route, width)
        ripped = [n for n in order if n in self.routes]
        self.history.append(list(order))
        self.routes = routes
        return dict(
            order=list(order),
            kept=list(kept),
            ripped=ripped,
            conflicts=conflicts,
            paths={k: r.model_dump(mode="json")["paths"] for k, r in routes.items()},
        )
