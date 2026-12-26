"""Read back each placement and separately route only its designated signal nets."""

from math import dist

from ..board import children
from ..planning.geometry import Layout, net
from ..real.dataset import error_counts
from ..routing.board import Case, Scene
from ..routing.grade import evaluate, geometry, metrics
from ..routing.search import NoPath, Policy, solve
from .board import move, pins, placement_checks, same_board, save
from .trade import TARGET, measurements, scales
from .trade import evaluate as trade_grade

WIDTH = 0.2
STEP = 0.2


def links(root, task):
    points = pins(root)
    result = []
    for link in task.links:
        a, name = points[link.pin]
        b, peer = points[link.target]
        if not name or name != peer:
            raise ValueError("The two pads must share a named net")
        result.append(dict(net=name, a=a, b=b, span=round(dist(a, b), 6)))
    return result


def probe(root, task, spans, folder, opens, project=None):
    """Run the same router in work-order order. Earlier nets block subsequent nets."""
    trial = root.copy()
    specs = {}
    all_pins = pins(root)
    for link, span in zip(task.links, spans, strict=True):
        signal = span["net"]
        if signal in specs:
            if specs[signal][2].max_route != link.max_route:
                raise ValueError("Expected a single routing budget per net")
            continue
        points = {p: xy for p, (xy, n) in all_pins.items() if n == signal}
        order = [link.target, *sorted(set(points) - {link.pin, link.target}), link.pin]
        x, y, u, v = task.window
        xs, ys = zip(*points.values(), strict=True)
        window = (min(x, *xs) - 1, min(y, *ys) - 1, max(u, *xs) + 1, max(v, *ys) + 1)
        case = Case(f"{task.id}.{signal}", "Placement probe", signal, WIDTH, window)
        scene = Scene(trial, case, pin_count=len(order))
        specs[signal] = (case, len(order), link)
        try:
            route = solve(scene, Policy(order=order, step_mm=STEP))
        except NoPath:
            continue
        route.append_to(trial, case)
    actual, drc = save(trial, folder / "probe.kicad_pcb", project)
    errors, remaining = error_counts(drc)
    bare = [actual[0], *(o for o in actual[1:] if str(o[0]) != "segment")]
    layout = Layout(actual)
    nets = {}
    for case, size, link in specs.values():
        scene = Scene(actual, case, layout=layout, pin_count=size)
        copper = geometry(actual, case)
        _, _, connected, spec, clear = evaluate(scene, copper)
        measured = metrics(copper)
        nets[case.signal] = dict(
            **measured,
            connected=connected,
            valid=clear and spec,
            within_limit=connected and measured["length_mm"] <= link.max_route,
            tracks=copper["tracks"],
        )
    lengths = [n["length_mm"] for n in nets.values()]
    delta = round(max(lengths) - min(lengths), 6)
    passed = (
        same_board(root, bare)
        and all(net(track) in nets for track in children(actual, "segment"))
        and not errors
        and remaining == opens - sum(size - 1 for _, size, _ in specs.values())
        and all(n["connected"] and n["valid"] for n in nets.values())
        and not any(
            v["type"] == "track_dangling" and not v.get("excluded") for v in drc["violations"]
        )
    )
    return dict(
        nets=nets,
        errors=errors,
        opens=remaining,
        connected=passed,
        total=round(sum(lengths), 6),
        delta=delta,
        budget=passed
        and all(n["within_limit"] for n in nets.values())
        and (task.routed_balance is None or delta <= task.routed_balance),
    )


def measure(root, task, plan, folder, opens, project=None):
    expected = move(root, task, plan)
    actual, drc = save(expected, folder / "placed.kicad_pcb", project)
    errors, remaining = error_counts(drc)
    issues = placement_checks(actual, task)
    checks = dict(
        preserved=same_board(expected, actual),
        window=not issues["outside"],
        board_edge=not issues["edge"],
        courtyards=not issues["overlaps"],
        design_rules=not errors and remaining == opens,
    )
    legal = all(checks.values())
    spans = links(actual, task)
    lengths = [s["span"] for s in spans]
    delta = round(max(lengths) - min(lengths), 6)
    checks["proximity"] = all(
        s["span"] <= link.max_span for link, s in zip(task.links, spans, strict=True)
    )
    if task.balance is not None:
        checks["balance"] = delta <= task.balance
    routing = probe(actual, task, spans, folder, opens, project) if legal else None
    checks["routable"] = bool(routing and routing["connected"])
    checks["route_budget"] = bool(routing and routing["budget"])
    record = dict(
        plan=plan.model_dump(mode="json"),
        checks=checks,
        legal=legal,
        passed=all(checks.values()),
        spans=spans,
        span_total=round(sum(lengths), 6),
        span_delta=delta,
        issues=issues,
        errors=errors,
        opens=remaining,
        probe=routing,
    )
    if task.profile:
        record["trade"] = trade_grade(
            measurements(actual, task, routing), task.profile, record["passed"], scales(task)
        )
    return record


def grade(record, reference):
    if "trade" in record:
        trade = record["trade"]
        score = trade["scores"][trade["profile"]]
        return {**record, "score": score, "passed": trade["feasible"] and score >= TARGET}
    score = 0
    if record["passed"]:
        score = (
            60
            + 20 * min(1, reference["span_total"] / record["span_total"])
            + 20 * min(1, reference["probe"]["total"] / record["probe"]["total"])
        )
    return {**record, "score": round(score, 3)}
