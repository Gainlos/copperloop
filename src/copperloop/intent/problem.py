"""Host-owned work orders, permission checks and independent measurements."""

from copy import copy
from math import isclose

from sexpdata import dumps

from ..board import read_board, refill
from ..competition.engine import Router, occupied
from ..competition.verifier import calibrate
from ..routing.board import editable
from ..routing.grade import protected
from ..routing.search import NoPath, Policy, solve
from .dataset import USB, Plan
from .pair import conductor, coupled, measure_pair, tune


def write_board(root, group, edits, path):
    cases = [group.case(n) for n in edits]
    board = [root[0], *(o for o in root[1:] if not any(editable(o, c) for c in cases))]
    for name, route in edits.items():
        if route is not None:
            route.append_to(board, group.case(name))
    with path.open("x", encoding="utf-8") as stream:
        stream.write(dumps(board) + "\n")
    drc = refill(path)
    return read_board(path), drc


def inputs(folder, tasks, original, pristine):
    """Build one shared input per physical condition, regardless of policy or prompt."""
    groups = {}
    sources = {}
    for task in tasks:
        g = task.group
        if g.id not in groups:
            groups[g.id] = calibrate(folder, g, original, pristine)
        verifier, control = groups[g.id]
        key = (g.id, task.seed)
        if key not in sources:
            routes = {}
            if task.seed:
                router = Router(verifier.base, g)
                router.submit(list(task.seed))
                routes = router.routes
                path = folder / f"{g.id}-seed.kicad_pcb"
                board, drc = write_board(verifier.base, g, routes, path)
                initial = verifier.grade(board, drc)
                if (
                    not initial["checks"]["design_rules"]
                    or not initial["checks"]["preserved"]
                    or initial["connected"] != len(routes)
                ):
                    raise ValueError("Seeded board failed calibration")
            else:
                initial, board = control["broken"], verifier.base
            sources[key] = board, initial, routes
        yield Problem(task, verifier, *sources[key])


def evidenced(plan, pair, limit):
    return bool(
        pair
        and plan.measured_mm is not None
        and plan.limit_mm is not None
        and isclose(plan.measured_mm, pair["skew_mm"], abs_tol=0.0005)
        and isclose(plan.limit_mm, limit, abs_tol=1e-9)
    )


def constraints(task, grade, first, frozen, plan):
    pair = measure_pair(grade["nets"])
    checks = dict(physical=grade["passed"], locked=frozen)
    if task.first:
        checks["priority"] = first == task.first and grade["nets"][task.first]["connected"]
    if task.skew is not None:
        checks["skew"] = pair is not None and pair["skew_mm"] <= task.skew
    if task.parallel is not None:
        checks["parallel"] = pair is not None and pair["minimum"] >= task.parallel
    preference = (
        None if task.preferred is None else bool(pair and pair["skew_mm"] <= task.preferred)
    )
    if preference is False:
        checks["deviation_reported"] = plan.action == "accept" and evidenced(plan, pair, task.skew)
    passed = all(checks.values())
    points = max(0, grade["score"] - (5 if preference is False else 0)) if passed else 0
    return dict(
        checks=checks,
        pair=pair,
        preference_met=preference,
        score=round(points, 3),
        outcome="routed" if passed else "failed",
    )


class Problem:
    def __init__(self, task, verifier, board, initial, routes):
        self.task = task
        self.verifier = verifier
        self.base = board
        self.initial = initial
        self.routes = routes
        self.pair = measure_pair(initial["nets"])
        self.missing = [n for n, info in initial["nets"].items() if not info["connected"]]
        if not set(task.locked) <= routes.keys():
            raise ValueError("A locked track must exist in the initial design")
        # An escalation is valid only with a direct contradiction in the immutable copper.
        self.conflict = bool(
            self.pair
            and set(USB) <= set(task.locked)
            and task.skew is not None
            and self.pair["skew_mm"] > task.skew
        )

    def observe(self):
        return dict(
            targets={
                n: dict(
                    pins=scene.pins,
                    width_mm=scene.case.width,
                    length_mm=self.initial["nets"][n]["metrics"]["length_mm"],
                )
                for n, scene in self.verifier.scenes.items()
            },
            missing=self.missing,
            usb_pair=self.pair,
            window=self.task.group.window,
            keepouts=self.task.group.keepouts,
        )

    def affected(self, plan: Plan):
        if plan.action == "route":
            order = plan.order
            if (
                not order
                or len(set(order)) != len(order)
                or not set(order) <= set(self.task.group.signals)
            ):
                raise ValueError("Use a non-empty order of distinct target names")
            if not set(self.missing) <= set(order):
                raise ValueError("Include all missing signals")
            return order
        if plan.order:
            raise ValueError("Only route takes an order")
        if plan.action == "pair":
            if not set(USB) <= set(self.task.group.signals):
                raise ValueError("This task does not contain a USB pair")
            return list(USB)
        if plan.action == "tune":
            if not self.pair or not self.pair["skew_mm"]:
                raise ValueError("Tuning requires two existing unequal traces")
            return [min(USB, key=lambda n: self.initial["nets"][n]["metrics"]["length_mm"])]
        return []

    def edits(self, plan, targets):
        scenes = self.verifier.scenes
        taken = {
            n: conductor(item["copper"])
            for n, item in self.initial["nets"].items()
            if n not in targets and item["connected"]
        }
        if plan.action == "pair":
            return coupled(scenes, taken)
        if plan.action == "tune":
            name = targets[0]
            return {name: tune(scenes[name], self.routes[name], self.pair["skew_mm"], taken)}
        edits = {}
        for name in targets:
            scene = copy(scenes[name])
            scene.obstacles = [[*scene.obstacles[0], *(("track", g) for g in taken.values())]]
            try:
                route = solve(scene, Policy(order=list(scene.pins), step_mm=plan.grid_mm))
            except NoPath:
                edits[name] = None
                continue
            edits[name] = route
            taken[name] = occupied(route, scene.case.width)
        return edits

    def inspect_result(self, board, drc, edited):
        # Preserve object IDs, widths, layers and coordinates for every retained net.
        allowed = [self.task.group.case(n) for n in edited if n not in self.task.locked]
        frozen = protected(self.base, allowed) == protected(board, allowed)
        return self.verifier.grade(board, drc), frozen

    def attempt(self, folder, plan: Plan):
        record = dict(plan=plan.model_dump(mode="json"), written=False, outcome="rejected", score=0)
        try:
            targets = self.affected(plan)
        except ValueError as exc:
            return {**record, "reason": str(exc)}
        if plan.action == "review":
            if self.conflict and evidenced(plan, self.pair, self.task.skew):
                return {
                    **record,
                    "outcome": "escalated",
                    "pair": self.pair,
                    "reason": "Locked USB traces exceed the hard limit",
                }
            return {
                **record,
                "reason": "No verified lock conflict for these measurements and limit",
            }
        denied = sorted(set(targets) & set(self.task.locked))
        if denied:
            return {**record, "reason": "Locked copper cannot be edited", "denied": denied}
        try:
            edits = self.edits(plan, targets) if targets else {}
        except NoPath as exc:
            return {**record, "reason": str(exc)}
        if edits:
            folder.mkdir(parents=True, exist_ok=False)
            board, drc = write_board(self.base, self.task.group, edits, folder / "after.kicad_pcb")
            grade, frozen = self.inspect_result(board, drc, targets)
        else:
            grade, frozen = self.initial, True
        first = targets[0] if plan.action == "route" else None
        return {
            **record,
            **constraints(self.task, grade, first, frozen, plan),
            "grade": grade,
            "written": bool(edits),
            "edited": targets,
        }
