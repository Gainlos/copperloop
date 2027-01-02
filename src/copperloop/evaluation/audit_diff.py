"""Compare two labeled grading runs. Score, attribution and map are separate axes."""

from hashlib import sha256
from math import isfinite

from shapely import LineString

from ..return_path.geometry import EPS
from . import grader_audit
from .audit import require, verify_grade
from .board import Route, bend_count
from .diagnostics import failures
from .metrics import OUTCOMES
from .registry import registry
from .session import compact

PROTOCOL = "copperloop-grader-audit-0.9.3"


def _nonnegative(x):
    return type(x) in (int, float) and isfinite(x) and x >= 0


def _validate_observation(case, row, spec):
    """Check identity separately from the historical scorer's decision."""
    require(
        row["task"] == case["task"]
        and row["expected"] == case["expected"]
        and row["map"] == case.get("map"),
        "fixture label",
    )
    grade, geometry = row["grade"], row["geometry"]
    outcome = grade["outcome"]
    require(outcome in OUTCOMES and grade["passed"] is (outcome == "passed"), "grade status")
    checks = grade.get("checks", {})
    require(all(type(v) is bool for v in checks.values()), "gate type")
    if checks.get("chain"):
        path = Route(waypoints=case["waypoints"]).path(spec["ends"])
        require(grade["points"] == path, "fixture path")
        require(
            {"angles", "spec", "window", "route_length"} <= checks.keys(), "missing route checks"
        )
    else:
        require(grade["points"] == [] and grade["metrics"] is None, "unmeasured path")
    if outcome == "invalid":
        require(not checks, "invalid grade checks")
    else:
        require(
            {"chain", "drc", "connected", "no_dangling", "reference", "locked"} <= checks.keys(),
            "gates",
        )
        require(all(type(grade[k]) is int and grade[k] >= 0 for k in ("errors", "opens")), "counts")
        require(
            checks["drc"] == (grade["errors"] == 0)
            and checks["connected"] == (grade["opens"] == 0),
            "DRC evidence",
        )
    m = grade["metrics"]
    if m is not None:
        require(
            type(m["bends"]) is int
            and m["bends"] == bend_count(path)
            and m["length_mm"] == round(LineString(path).length, 6),
            "recorded route shape",
        )
        require(
            all(
                _nonnegative(m[k])
                for k in ("gap_mm", "length_mm", "exposed_mm", "supported_pct", "bends")
            )
            and m["gap_mm"] <= m["exposed_mm"] <= m["length_mm"]
            and m["supported_pct"] <= 100,
            "route measurements",
        )
    if geometry is not None:
        require(
            checks.get("chain")
            and all(_nonnegative(geometry[k]) for k in ("merged_overlap_mm", "open_intrusion_mm")),
            "geometry",
        )
    expected = grader_audit.compare(case, grade, geometry)
    require(all(row[k] == v for k, v in expected.items()), "stale fixture verdict")
    # A different policy can issue a different verdict on identical measurements.
    # Retain it in the diff and flag disagreement, rather than treating it as truth.
    try:
        verify_grade(grade, spec)
    except ValueError:
        return False
    return True


def _index(data, cases, specs):
    require(data["protocol"] == PROTOCOL, "audit protocol")
    digest = sha256(compact(cases).encode()).hexdigest()
    require(data["cases_sha256"] == digest, "frozen fixture digest")
    require(set(data["boards"]) == set(specs), "fixture board set")
    for task, card in data["boards"].items():
        require(
            card["project"] == specs[task]["spec"]["project"] and card["split"] == "development",
            "board",
        )
    rows = data["rows"]
    indexed = {r["id"]: (i, r) for i, r in enumerate(rows)}
    require(len(indexed) == len(rows) and set(indexed) == {c["id"] for c in cases}, "fixture IDs")
    observations = {}
    for case in cases:
        i, row = indexed[case["id"]]
        spec = specs[case["task"]]["spec"]
        consistent = _validate_observation(case, row, spec)
        observations[case["id"]] = dict(
            source=f"/rows/{i}",
            grade=row["grade"],
            geometry=row["geometry"],
            failed_checks=failures(row["grade"]),
            verdict=row["verdict"],
            map_error=row["map_error"],
            matches_current_policy=consistent,
        )
    require(
        data["counts"] == grader_audit.summarize(rows)
        and all(type(n) is int for n in data["counts"].values()),
        "stale audit totals",
    )
    return observations


def _changes(a, b):
    old, new = a["grade"], b["grade"]
    axes = {
        "acceptance": old["passed"] != new["passed"],
        "attribution": old["outcome"] != new["outcome"] or a["failed_checks"] != b["failed_checks"],
        "checks": old.get("checks") != new.get("checks"),
        "measurements": any(old.get(k) != new.get(k) for k in ("metrics", "errors", "opens")),
        "map": a["geometry"] != b["geometry"] or a["map_error"] != b["map_error"],
    }
    return [k for k, changed in axes.items() if changed]


def sensitivity(cases, reference, specs):
    """Offline counterfactuals change only a gate on recorded data, never native measurements."""
    probes = {
        name: []
        for name in ("ignore_gap", "zero_gap", "ignore_drc", "merged_as_gate", "generic_failure")
    }
    for case in cases:
        key = case["id"]
        row = reference[key]
        g = row["grade"]
        m = g["metrics"]
        limit = specs[case["task"]]["spec"]["gap_limit_mm"]
        variants = {}
        if g["outcome"] == "projection":
            variants["ignore_gap"] = "passed"
            variants["generic_failure"] = "base_failed"
        if g["passed"] and m and m["gap_mm"] > EPS:
            variants["zero_gap"] = "projection"
        if row["failed_checks"] == ["drc"] and m and m["gap_mm"] <= limit + EPS:
            variants["ignore_drc"] = "passed"
        if g["passed"] and row["geometry"] and row["geometry"]["merged_overlap_mm"] > 0:
            variants["merged_as_gate"] = "base_failed"
        for name, outcome in variants.items():
            changed = {**g, "passed": outcome == "passed", "outcome": outcome}
            result = grader_audit.compare(case, changed, row["geometry"])
            if result["verdict"] != "match" and row["verdict"] == "match":
                probes[name].append(dict(id=key, verdict=result["verdict"]))
    return probes


def compare(before, after):
    cases = grader_audit.load_cases()
    specs = registry()
    left, right = (_index(data, cases, specs) for data in (before, after))
    require(before["boards"] == after["boards"], "board metadata drift")
    require(before["kicad"] == after["kicad"], "KiCad version drift")
    entries = []
    for case in cases:
        key = case["id"]
        a, b = left[key], right[key]
        changes = _changes(a, b)
        entries.append(
            dict(
                id=key,
                task=case["task"],
                purpose=case["purpose"],
                expected=case["expected"],
                map=case.get("map"),
                required_failures=case["failed_checks"],
                gap_limit_mm=specs[case["task"]]["spec"]["gap_limit_mm"],
                before=a,
                after=b,
                changes=changes,
            )
        )
    summary = dict(
        cases=len(entries),
        changed=sum(bool(e["changes"]) for e in entries),
        acceptance_flips=sum("acceptance" in e["changes"] for e in entries),
        attribution_only=sum(
            "attribution" in e["changes"] and "acceptance" not in e["changes"] for e in entries
        ),
        map_changes=sum("map" in e["changes"] for e in entries),
        policy_disagreements=sum(not e["after"]["matches_current_policy"] for e in entries),
        before=before["counts"],
        after=after["counts"],
    )
    return dict(
        kind="audit",
        protocol=PROTOCOL,
        cases_sha256=before["cases_sha256"],
        summary=summary,
        entries=entries,
        probes=sensitivity(cases, left, specs),
    )
