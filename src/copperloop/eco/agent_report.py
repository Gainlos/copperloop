"""Audit the ECO decision log and rebuild it without a network, models or KiCad."""

import re
from collections import Counter
from math import isfinite
from statistics import mean

from shapely import LineString, box, union_all
from shapely.errors import GEOSException

from .actions import PROTOCOL, Decision, passed, validate
from .dataset import ORDERS, VERSION
from .report import audit_grade, render


def originals(order, view):
    from .actions import brief

    nets = view["nets"]
    if set(nets) != set(order.nets) or view != dict(**brief(order), nets=nets):
        raise ValueError("Wrong ECO observation")
    tracks = {}
    for name, item in nets.items():
        edges = [[t["start"], t["end"]] for t in item["segments"]]
        old = union_all([LineString(e).buffer(order.width / 2) for e in edges])
        gap = box(*item["bounds_after"]).distance(old)
        shift = (order.target.x - order.start.x, order.target.y - order.start.y)
        if (
            not edges
            or item["gap_mm"] != round(gap, 8)
            or any(
                abs(a + d - b) > 1e-7
                for a, b, d in zip(item["pad_before"], item["pad_after"], shift, strict=True)
            )
        ):
            raise ValueError("Invalid pad measurements")
        tracks[name] = dict(segments=edges)
    return tracks


def audit_row(row, *, policy=None):
    order = ORDERS[row["case"]]
    usage = row["usage"]
    attempts = row["attempts"]
    elapsed = usage["elapsed_seconds"]
    if (
        order.public() != row["order"]
        or not isinstance(attempts, list)
        or (not attempts and not row["error"])
        or (row["error"] is not None and not row["error"].isidentifier())
        or any(
            type(usage[k]) is not int or usage[k] < 0
            for k in ("input_tokens", "output_tokens", "requests", "tool_calls")
        )
        or type(elapsed) not in (float, int)
        or not isfinite(elapsed)
        or elapsed < 0
    ):
        raise ValueError("Invalid ECO run")
    original = originals(order, row["observation"])
    if policy is not None:
        from .guard import rejection
        from .preflight import geometry

        facts = geometry(row["observation"])
    for i, trial in enumerate(attempts):
        choice = Decision.model_validate(trial["decision"])
        validate(order, attempts[:i], choice)
        if policy is not None:
            blocked = rejection(policy, facts, choice.model_dump(mode="json"))
            if blocked:
                if trial != blocked:
                    raise ValueError("Missing or invalid geometry rejection")
                continue
            if "conflicts" in trial:
                raise ValueError("Unexpected geometry rejection")
        grade = trial["grade"]
        if grade is None:
            allowed = {
                f"No collinear extension on {e.net}"
                if e.action == "extend"
                else f"No A* path on {e.net}"
                for e in choice.edits
                if e.action != "keep"
            }
            if trial["issue"] not in allowed:
                raise ValueError("Missing grade or invalid routing failure")
            continue
        if trial["issue"] is not None or grade["review"] != choice.review_net:
            raise ValueError("Decision and grade disagree")
        audit_grade(order, original, grade)
        if choice.review_net:
            name = order.frozen_net
            expected = bool(name and row["observation"]["nets"][name]["gap_mm"] > 0)
            if grade["checks"]["conflict"] != expected or not grade["checks"]["unchanged"]:
                raise ValueError("Invalid frozen-net review")
        for e in choice.edits:
            route = grade["routes"][e.net]
            if e.action == "keep" and sorted(route["segments"]) != sorted(
                original[e.net]["segments"]
            ):
                raise ValueError("Changed trace labeled keep")
            if e.action == "extend" and not (
                route["retained_mm"] == route["original_mm"] < route["length_mm"]
            ):
                raise ValueError("Invalid extension")


def audit(data):
    rows = data["rows"]
    if (
        data["protocol"] != PROTOCOL
        or data["dataset"] != VERSION
        or not re.fullmatch(r"deepseek:[\w.\-]+", data["model"])
        or not isinstance(data["kicad"], str)
        or not rows
        or len({r["case"] for r in rows}) != len(rows)
    ):
        raise ValueError("Invalid ECO run metadata")
    for r in rows:
        audit_row(r)
    submitted = [r["attempts"] for r in rows if r["attempts"]]
    winners = [a[-1]["grade"] for a in submitted if passed(a[-1])]
    first = sum(passed(a[0]) for a in submitted)
    reviews = sum(g["review"] is not None for g in winners)
    actions = Counter(dict.fromkeys(("keep", "extend", "reroute", "review"), 0))
    for a in submitted:
        for t in a:
            choice = t["decision"]
            if choice["review_net"]:
                actions["review"] += 1
            else:
                actions.update(e["action"] for e in choice["edits"])
    return dict(
        cases=len(rows),
        first=first,
        passed=len(winners),
        repairs=len(winners) - reviews,
        reviews=reviews,
        recovered=len(winners) - first,
        tokens=sum(r["usage"]["input_tokens"] + r["usage"]["output_tokens"] for r in rows),
        mean=round(mean([g["score"] for g in winners] + [0] * (len(rows) - len(winners))), 3),
        actions=dict(actions),
        submissions=sum(map(len, submitted)),
        rejected_reviews=actions["review"] - reviews,
        build_failures=sum(t["grade"] is None for a in submitted for t in a),
        run_errors=sum(r["error"] is not None for r in rows),
    )


def report(root, data, validate_only=False):
    try:
        stats = audit(data)
    except (TypeError, KeyError, IndexError, AttributeError, ArithmeticError, GEOSException) as exc:
        raise ValueError("Malformed ECO agent evidence") from exc
    if not validate_only:
        render(root, data, stats, "agent.html")
