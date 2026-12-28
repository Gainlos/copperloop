"""Feedback-conditioned placement search over public geometry and this trial's measurements."""

from dataclasses import dataclass
from math import dist, hypot

import numpy as np
from shapely import Point, Polygon, box, union_all
from shapely.ops import nearest_points

from .dataset import LIMIT, Plan, TradeGoal
from .joint import batch_plans, placement_order
from .search import BEAM, rotate_offset
from .trade import TARGET, evaluate

NEAR = 6


@dataclass(frozen=True)
class Policy:
    """Switches for controlled retries. Defaults preserve the v0.6.2 policy."""

    backtrack: bool = True
    access: bool = True
    restart: bool = True


FULL = Policy()


def failures(view, row):
    """Keep placement, span, connectivity and length failures distinct."""
    faults = []
    if not row["legal"]:
        faults.append(
            dict(
                kind="geometry",
                refs=sorted(
                    set(
                        row["issues"]["outside"]
                        + row["issues"]["edge"]
                        + [n for pair in row["issues"]["overlaps"] for n in pair]
                    )
                ),
            )
        )
    seen = set()
    for link, span in zip(view["links"], row["spans"], strict=True):
        signal = link["net"]
        if span["span"] > link["max_span"]:
            faults.append(
                dict(kind="span", net=signal, actual=span["span"], limit=link["max_span"])
            )
        if not row["probe"] or signal in seen:
            continue
        seen.add(signal)
        net = row["probe"]["nets"][signal]
        if not net["connected"] or not net["valid"]:
            faults.append(dict(kind="blocked", net=signal))
        elif not net["within_limit"]:
            faults.append(
                dict(kind="length", net=signal, actual=net["length_mm"], limit=link["max_route"])
            )
    if not faults and not row["trade"]["feasible"]:
        faults.append(dict(kind="verification"))
    return faults


def diagnose(view, history, *, policy=FULL):
    if not history or len(history) >= LIMIT or any(r["passed"] for r in history):
        raise ValueError("Recovery requires a failed attempt and remaining budget")
    issues = [failures(view, r) for r in history]

    # Score is zero on a hard failure. Break those ties by physical progress.
    def quality(i):
        r = history[i]
        return (
            r["trade"]["feasible"],
            r["score"],
            r["legal"],
            -sum(f["kind"] == "blocked" for f in issues[i]),
            -len(issues[i]),
        )

    best = max(range(len(history)), key=quality) if policy.backtrack else len(history) - 1
    anchor = history[best]
    feasible = anchor["trade"]["feasible"]
    near = feasible and TARGET - anchor["score"] <= NEAR
    faults = issues[best]
    nets = {f.get("net") for f in faults}
    names = [n for f in faults for n in f.get("refs", [])]
    for link in view["links"]:
        if link["net"] in nets:
            names.extend(p.split(".")[0] for p in (link["pin"], link["target"]))
    focus = list(dict.fromkeys(n for n in names if n in view["moving"]))
    weights = view["trade"]["weights"]
    losses = (
        {k: round(w - anchor["trade"]["points"][k], 3) for k, w in weights.items()}
        if feasible
        else {}
    )
    # Allocate more slots to a different basin after an unsuccessful repair.
    retry = len(history) > 1
    primary = (32 if not retry else 20) if near else (28 if not retry else 16)
    return dict(
        anchor=best + 1,
        backtrack=best != len(history) - 1,
        remaining=LIMIT - len(history),
        kind="refine" if near else "rebalance" if feasible else "reroute",
        route_risk=any(f["kind"] in ("blocked", "length") for fs in issues for f in fs),
        focus=focus,
        issues=faults,
        losses=losses,
        widths=[primary, BEAM - primary] if policy.restart else [BEAM],
    )


def bounds(view, p):
    w, h = view["moving"][p.ref]["size"]
    if p.angle % 180:
        w, h = h, w
    return p.x - w / 2, p.y - h / 2, p.x + w / 2, p.y + h / 2


def escape_axes(view):
    """Estimate the outward direction at each fixed pad from its public courtyard."""
    obstacles = {o["ref"]: Polygon(o["outline"]) for o in view["obstacles"]}
    axes = {}
    for pin, xy in view["fixed_pins"].items():
        shape = obstacles.get(pin.split(".")[0])
        point = Point(xy)
        if shape is None or not shape.contains(point):
            continue
        _, q = nearest_points(point, shape.boundary)
        dx, dy = q.x - xy[0], q.y - xy[1]
        length = hypot(dx, dy)
        if length > 1e-6:
            axes[pin] = (dx / length, dy / length)
    return axes


def access_cost(view, axes, coords):
    """Penalize approaches from behind a package and long sideways detours."""
    cost = 0.0
    for link in view["links"]:
        pin, target = link["pin"], link["target"]
        if target not in axes or pin not in coords:
            continue
        x, y = coords[pin]
        u, v = coords[target]
        a, b = axes[target]
        forward = (x - u) * a + (y - v) * b
        side = abs((x - u) * b - (y - v) * a)
        cost += np.maximum(0, 0.4 - forward) + np.maximum(
            0, side - 0.8 * np.maximum(0, forward) - 0.4
        )
    return cost


def make_guide(view, axes, anchor, focus, local):
    """Score unplaced peers at their anchor during local search, preserving their space."""
    old = {p.ref: bounds(view, p) for p in anchor.placements}
    if local:
        from .joint import trade_cost

        gap_goal = TradeGoal(scope="refine", objective="shortest", separate=4)

    def guide(rects, coords):
        value = 0.0
        if local:
            if view["trade"]["profile"] == "separate":
                value = trade_cost(view, old | rects, coords, gap_goal)
            for n, (x, y, _, _) in rects.items():
                value += 1.8 * np.hypot(x - old[n][0], y - old[n][1])
        else:
            value = 3 * access_cost(view, axes, coords)
            for n in focus:
                if n in rects:
                    x, y, u, v = rects[n]
                    a, b, c, d = old[n]
                    value += 3 * np.maximum(0, 1 - np.hypot(x + u - a - c, y + v - b - d) / 2)
        return value

    return guide


def estimate(view, plan, axes, anchor, local):
    """Cheap ranking only. No router, original board, reference plans or hidden grades."""
    bodies = {p.ref: box(*bounds(view, p)) for p in plan.placements}
    pins = dict(view["fixed_pins"])
    for p in plan.placements:
        for pin, offset in view["moving"][p.ref]["offsets"].items():
            dx, dy = rotate_offset(*offset, p.angle)
            pins[pin] = (p.x + dx, p.y + dy)
    first, second = view["trade"]["groups"].values()
    area = union_all(list(bodies.values())).envelope.area
    gap = min(bodies[a].distance(bodies[b]) for a in first for b in second)
    spans = [dist(pins[link["pin"]], pins[link["target"]]) for link in view["links"]]
    excess = sum(max(0, d - link["max_span"]) for d, link in zip(spans, view["links"], strict=True))
    trade = view["trade"]
    previous = anchor["trade"]["raw"]
    wire = sum(spans)
    if local:
        wire = max(0, previous["wire"] + wire - anchor["span_total"])
    # Do not assume unmeasured congestion improvement.
    crowded = previous["crowded"]
    if crowded is None:
        crowded = trade["zero_full"]["crowded"][0] / 2
    raw = dict(area=area, gap=gap, wire=wire, crowded=crowded)
    estimate = evaluate(dict(raw=raw), trade["profile"], True, trade["zero_full"])["scores"][
        trade["profile"]
    ]
    penalty = float(access_cost(view, axes, pins))
    return dict(excess=round(excess, 6), proxy=estimate, access=round(penalty, 4))


def branches(view, request, diag):
    compact = view["trade"]["profile"] == "compact"
    local = diag["kind"] == "refine"
    first = list(dict.fromkeys(diag["focus"] + request.first))
    primary = request.model_copy(
        update=dict(
            scope="refine" if local else "global",
            first=first,
            compact=max(request.compact, 2) if compact else min(request.compact, 1),
            separate=min(request.separate, 1) if compact else max(request.separate, 4),
        )
    )
    # A different objective and order escape a local minimum or a blocked fanout.
    reverse = diag["remaining"] == 1
    alternate = TradeGoal(
        scope="global",
        objective="minimax" if not reverse else "balanced",
        first=list(view["moving"])[::-1] if reverse else [],
        compact=3 if compact else 0.4,
        separate=1 if compact else 5,
        spread=2 if not reverse else 0.5,
    )
    return (("local" if local else "access", primary), ("restart", alternate))


def recover(view, request, history, *, policy=FULL, widths=None):
    request.check(view["moving"])
    diag = diagnose(view, history, policy=policy)
    if widths is not None:
        if (
            len(widths) != 1 + int(policy.restart)
            or any(type(w) is not int or w < 1 for w in widths)
            or sum(widths) != BEAM
        ):
            raise ValueError("Invalid search allocation")
        diag["widths"] = widths
    index = diag["anchor"] - 1
    anchor = history[index]
    previous = [Plan.model_validate(r["plan"]) for r in history]
    previous.append(previous.pop(index))
    axes = escape_axes(view) if policy.access else {}
    choices = []
    evidence = []
    search = branches(view, request, diag)
    if not policy.restart:
        search = search[:1]
    for (name, goal), beam in zip(search, diag["widths"], strict=True):
        local = name == "local"
        guide = (
            make_guide(view, axes, previous[-1], diag["focus"], local)
            if name != "restart"
            else None
        )
        try:
            plans = batch_plans(
                view, "search", goal, previous, reserve=local, beam=beam, guide=guide
            )
        except ValueError as exc:
            if not str(exc).startswith("No free joint placement"):
                raise
            plans = []
        options = []
        for i, plan in enumerate(plans):
            values = estimate(view, plan, axes, anchor, local)
            # A near-threshold local prediction carries less uncertainty than a restart.
            merit = values["proxy"] - (10 if diag["route_risk"] else 3) * values["access"]
            if local and values["proxy"] >= TARGET:
                merit += 8
            rank = (values["excess"], -round(merit, 4))
            options.append(dict(**values, merit=round(merit, 4)))
            choices.append((rank, name, i + 1, goal, plan))
        evidence.append(
            dict(branch=name, beam=beam, goal=goal.model_dump(mode="json"), options=options)
        )
    if not choices:
        raise ValueError("No distinct placement for recovery")
    _, name, position, goal, plan = min(choices, key=lambda c: c[0])
    return plan, dict(
        **diag,
        branches=evidence,
        chosen=name,
        position=position,
        order=placement_order(view, "search", goal),
    )


def submit_repair(problem, folder, request, history):
    plan, trace = recover(problem.view, request, history)
    record = problem.submit(folder, plan)
    record.update(goal=request.model_dump(mode="json"), repair=trace, order=trace["order"])
    return record
