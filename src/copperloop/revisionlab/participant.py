"""One supplied draft, one preflight and at most one planning pass. No grading access."""

import re
from collections.abc import Callable
from copy import deepcopy
from itertools import pairwise

from shapely import LineString, Point, box, union_all

from . import search

_LIMIT = 32
_CHECKS = {"open", "short", "clearance"}
_GEOMETRY = ("origin", "sign", "tap", "via", "stub", "bends")
_FIELDS = {*_GEOMETRY, "series_k", "shunt_k"}


def _point(p):
    return (
        type(p) is list
        and len(p) == 2
        and all(type(v) in (int, float) and 0 < v <= 250 and v == round(v, 6) for v in p)
    )


def _channel(c):
    if type(c) is not dict or c.keys() != _FIELDS:
        return False
    origin = c["origin"]
    if not (
        type(origin) is list
        and len(origin) == 3
        and type(origin[2]) is int
        and origin[2] in (0, 90, 180, 270)
        and type(c["sign"]) is int
        and c["sign"] in (-1, 1)
        and type(c["via"]) is bool
        and (c["stub"] is None or c["via"] and _point(c["stub"]))
        and type(c["bends"]) is list
        and len(c["bends"]) <= 6
        and all(type(c[k]) is int and c[k] > 0 for k in ("series_k", "shunt_k"))
    ):
        return False
    path = [c["tap"], *c["bends"], origin[:2]]
    if c["stub"] is not None:
        path.insert(0, c["stub"])
    return all(_point(p) for p in path) and all(a != b for a, b in pairwise(path))


def _occupied(c):
    # Mirror the planner's conservative pair mask for a changed channel next
    # to a retained one. The two footprints and test pad share one envelope.
    o, s, tap = c["origin"], c["sign"], c["tap"]
    area = box(*search.place(o, -0.655, -0.73 * s), *search.place(o, 5.15, 2.73 * s))
    shapes = [area, Point(tap).buffer(0.41), LineString([tap, *c["bends"], o[:2]]).buffer(0.21)]
    if c["stub"] is not None:
        shapes.append(LineString([c["stub"], tap]).buffer(0.21))
    return union_all(shapes)


def _validate(report, snapshot, count):
    if type(report) is not dict or report.get("snapshot") != snapshot:
        return "snapshot_mismatch"
    if report.get("status") in ("timeout", "partial"):
        return report["status"]
    checks = report.get("checks")
    affected = report.get("affected")
    if not (
        report.keys() == {"snapshot", "status", "checks", "affected", "other"}
        and report["status"] == "complete"
        and type(report["other"]) is bool
        and type(checks) is dict
        and checks.keys() == _CHECKS
        and all(v in ("pass", "fail") for v in checks.values())
        and type(affected) is list
    ):
        return "invalid_preflight"
    if not all(type(i) is int and 0 <= i < count for i in affected) or len(set(affected)) != len(
        affected
    ):
        return "invalid_affected"
    if affected and "fail" not in checks.values() and not report["other"]:
        return "inconsistent_preflight"
    return None


def solve(ask: Callable[[str, dict], dict]) -> dict:
    """Retain, replace or decline. A proposal still requires independent acceptance."""
    counts = dict(queries=0, pairs=0, steps=0)

    def outcome(reason, channels=None):
        status = "declined" if channels is None else ("retained" if channels == old else "revised")
        return dict(status=status, reason=reason, channels=deepcopy(channels), **counts)

    counts["queries"] += 1
    draft = ask("draft", {})
    if not (
        type(draft) is dict
        and draft.keys() == {"mode", "channels", "snapshot"}
        and draft["mode"] in ("report", "restart", "revise")
        and type(draft["snapshot"]) is str
        and re.fullmatch("[0-9a-f]{64}", draft["snapshot"])
        and type(draft["channels"]) is list
        and 1 <= len(draft["channels"]) <= 2
        and all(_channel(c) for c in draft["channels"])
    ):
        return outcome("invalid_draft")
    mode, old, snapshot = draft["mode"], deepcopy(draft["channels"]), draft["snapshot"]
    counts["queries"] += 1
    report = ask("preflight", {"snapshot": snapshot})
    problem = _validate(report, snapshot, len(old))
    if problem:
        return outcome(problem)
    if mode == "report":
        return outcome("report_only", old)
    affected = tuple(report["affected"])
    if mode == "revise":
        if "fail" in report["checks"].values() and not affected:
            return outcome("unlocalized")
        if report["other"]:
            return outcome("other_diagnostics")
        if "fail" not in report["checks"].values():
            return outcome("no_observed_fault", old)

    # A locally denied request is never sent to the host. Returning no
    # observation stops the pure planner while preserving its work counters.
    denied = None

    def observe(name, args):
        nonlocal denied
        if name not in ("brief", "anchors", "window"):
            denied = "unexpected_query"
        if counts["queries"] >= _LIMIT:
            denied = "query_budget"
        if denied:
            return None
        counts["queries"] += 1
        return ask(name, args)

    plan = search.solve(observe)
    counts.update(pairs=plan["pairs"], steps=plan["steps"])
    if denied:
        return outcome(denied)
    fresh = plan["channels"]
    if fresh is None:
        return outcome(plan["status"])
    if type(fresh) is not list or len(fresh) != len(old) or not all(map(_channel, fresh)):
        return outcome("invalid_proposal")
    if mode == "restart":
        return outcome("replanned" if fresh != old else "unchanged_plan", fresh)
    candidate = deepcopy(old)
    for i in affected:
        candidate[i].update({k: fresh[i][k] for k in _GEOMETRY})
    if candidate == old:
        return outcome("unchanged_geometry", old)
    if (
        len(affected) == 1
        and len(old) == 2
        and _occupied(candidate[0]).intersects(_occupied(candidate[1]))
    ):
        return outcome("merged_conflict")
    return outcome("affected_geometry", candidate)
