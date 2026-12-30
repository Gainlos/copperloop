"""Recompute metrics from recorded centre lines and reference polygons, offline."""

from itertools import pairwise
from math import isfinite

from shapely import box, union_all
from shapely.errors import GEOSException

from .agent import Plan, observation
from .fixtures import CASES, ENDS, MAX_ATTEMPTS, PROTOCOL, controls
from .geometry import coordinates, restore
from .verifier import reconstruct, score


def require(value, message):
    if not value:
        raise ValueError(f"Invalid return-path archive: {message}")


def plane_matches(case, copper):
    # KiCad rounds the edges of the synthetic rectangles during refill.
    expected = box(101, 81, 147, 109).difference(union_all([box(*r) for r in case.holes]))
    if case.island:
        expected = expected.union(box(*case.island))
    return copper.is_valid and expected.symmetric_difference(copper).area < 0.05


def check_trial(t, copper, control=None):
    pts = t["proposed"]
    require(
        2 <= len(pts) <= 18
        and all(
            len(p) == 2 and all(type(v) in (int, float) and isfinite(v) for v in p) for p in pts
        ),
        "coordinates",
    )
    require(tuple(pts[0]) == ENDS[0] and tuple(pts[-1]) == ENDS[1], "terminals")
    if control is not None:
        require(pts == [list(p) for p in control], "changed control")
    else:
        plan = Plan(waypoints=[dict(x=x, y=y) for x, y in pts[1:-1]])
        require(plan.points() == pts, "waypoint precision")
        usage = t["usage"]
        require(
            1 <= usage["requests"] <= 2
            and all(
                type(usage[k]) is int and usage[k] >= 0
                for k in ("requests", "input_tokens", "output_tokens")
            )
            and isfinite(usage["elapsed_s"])
            and usage["elapsed_s"] >= 0,
            "model usage",
        )
    path = reconstruct(list(pairwise(map(tuple, pts))))
    require(t["points"] == (coordinates(path.coords) if path is not None else []), "centre line")
    require(all(type(t[k]) is int and t[k] >= 0 for k in ("errors", "opens")), "DRC counts")
    require(all(type(v) is int and v > 0 for v in t["warnings"].values()), "warnings")
    require(
        all(type(v) is bool for v in t["checks"].values()) and type(t["passed"]) is bool,
        "check type",
    )
    base = dict(
        drc=t["errors"] == 0,
        connected=t["opens"] == 0,
        no_dangling=t["checks"]["no_dangling"],
        preserved=True,
        layer_width=True,
    )
    if any(k in t["warnings"] for k in ("track_dangling", "via_dangling")):
        require(not base["no_dangling"], "dangling copper")
    expected = score(path, copper, base)
    require(all(t[k] == v for k, v in expected.items()), "recomputed reference metrics or score")


def totals(trials):
    return dict(
        n=len(trials),
        passed=sum(t["passed"] for t in trials),
        drc_clean=sum(t["errors"] == t["opens"] == 0 for t in trials),
        unreferenced=sum(
            t["metrics"] is not None and bool(t["metrics"]["projection"]["gaps"]) for t in trials
        ),
        margin_only=sum(t["checks"]["projection"] and not t["checks"]["corridor"] for t in trials),
    )


BASE_CHECKS = ("drc", "connected", "no_dangling", "preserved", "layer_width", "geometry", "length")
OUTCOMES = ("topology", "base_failed", "no_ground", "projection", "margin_only", "passed")


def outcome(trial):
    checks = trial["checks"]
    if trial["metrics"] is None or not checks["topology"]:
        return "topology"
    if any(not checks[k] for k in BASE_CHECKS):
        return "base_failed"
    if not checks["ground"] or not trial["metrics"]["common_reference"]:
        return "no_ground"
    if not checks["projection"]:
        return "projection"
    if not checks["corridor"]:
        return "margin_only"
    return "passed"


def _enrich(trials, legacy):
    counts = dict.fromkeys(OUTCOMES, 0)
    for trial in trials:
        counts[outcome(trial)] += 1
    result = dict(legacy)
    result.update(
        unmeasurable=sum(t["metrics"] is None for t in trials),
        **counts,
    )
    return result


def statistics(data):
    """Audit the archive and add unambiguous submission outcomes for reporting."""
    result = audit(data)
    cases = data["cases"]
    baseline = [t for c in cases.values() for t in c["controls"].values()]
    result["controls"] = _enrich(baseline, result["controls"])
    if result["agent"] is not None:
        proposals = [t for c in cases.values() for t in c["attempts"]]
        agent = dict(result["agent"])
        agent.pop("failures")
        runtime = sum(c["failure"] is not None for c in cases.values())
        task = agent["cases"] - agent["final"]
        agent["task_failures"] = task
        agent["runtime_failures"] = runtime
        agent["budget_exhausted"] = sum(
            c["failure"] is None and not (c["attempts"] and c["attempts"][-1]["passed"])
            for c in cases.values()
        )
        agent["submissions"] = _enrich(proposals, agent["submissions"])
        result["agent"] = agent
    return result


def audit(data):
    try:
        cases = data["cases"]
        require(
            data["protocol"] == PROTOCOL and cases and set(cases) <= set(CASES), "protocol or cases"
        )
        require(isinstance(data["kicad"], str) and data["kicad"].startswith("10."), "KiCad version")
        live = data["model"] is not None
        require(not live or (isinstance(data["model"], str) and data["model"]), "model")
        baseline = []
        sessions = []
        for key, c in cases.items():
            case = CASES[key]
            require(c["observation"] == observation(case), "case observation")
            copper = restore(c["plane"])
            require(plane_matches(case, copper), "plane")
            require(set(c["controls"]) == set(dict(controls())), "control arms")
            for arm, pts in controls():
                t = c["controls"][arm]
                check_trial(t, copper, pts)
                baseline.append(t)
            rows = c["attempts"]
            failure = c["failure"]
            require(
                failure is None or (isinstance(failure, str) and failure.isidentifier()), "failure"
            )
            require(
                len(rows) <= MAX_ATTEMPTS and not any(t["passed"] for t in rows[:-1]),
                "budget or stop",
            )
            if live:
                require(
                    (len(rows) < MAX_ATTEMPTS and not (rows and rows[-1]["passed"]))
                    == (failure is not None),
                    "incomplete session",
                )
            else:
                require(not rows and not failure, "unassigned agent")
            for t in rows:
                check_trial(t, copper)
            sessions.append(rows)
        proposals = [t for session in sessions for t in session]
        return dict(
            controls=totals(baseline),
            agent=dict(
                cases=len(cases),
                first=sum(bool(r and r[0]["passed"]) for r in sessions),
                final=sum(bool(r and r[-1]["passed"]) for r in sessions),
                failures=sum(c["failure"] is not None for c in cases.values()),
                submissions=totals(proposals),
                **{
                    k: round(sum(t["usage"][k] for t in proposals), 3)
                    for k in ("input_tokens", "output_tokens", "requests", "elapsed_s")
                },
            )
            if live
            else None,
        )
    except (KeyError, TypeError, IndexError, AttributeError, ArithmeticError, GEOSException) as exc:
        raise ValueError("Malformed return-path archive") from exc
