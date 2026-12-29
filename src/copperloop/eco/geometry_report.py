"""Validate the visibility and timing of geometric facts and count residual errors."""

from collections import Counter

from shapely.errors import GEOSException

from .actions import passed
from .geometry_study import ARMS, PROTOCOL, design, validate_checks
from .preflight import conflicts, geometry
from .report import render
from .study import reply
from .study_report import checked_groups, contrast, success, summarize


def check_time(row):
    if row["checks"]:
        return row["checks"][0]["after"]
    return None


def summarize_geometry(rows, facts):
    result = summarize(rows)
    early = late = seen = flagged = first = ignored = extensions = 0
    kinds = Counter()
    for row in rows:
        index = check_time(row)
        if index == 0:
            early += 1
        elif index is not None:
            late += 1
        for j, t in enumerate(row["attempts"]):
            issues = conflicts(facts[row["case"]], t["decision"])
            visible = index is not None and j >= index
            seen += visible
            extensions += bool(t["issue"] and t["issue"].startswith("No collinear extension on "))
            if issues:
                flagged += 1
                first += j == 0
                ignored += visible
                kinds.update({reason for problems in issues.values() for reason in problems})
    result.update(
        clean_passed=sum(success(r) and r["error"] is None for r in rows),
        limit_stops=sum(r["error"] == "UsageLimitExceeded" for r in rows),
        checked=early + late,
        early=early,
        late=late,
        skipped=len(rows) - early - late,
        flagged=flagged,
        initial_conflicts=first,
        after_check=seen,
        after_check_conflicts=ignored,
        conflict_types=dict(kinds),
        bad_extension=extensions,
        requests=sum(r["usage"]["requests"] for r in rows),
        tool_calls=sum(r["usage"]["tool_calls"] for r in rows),
        first_by_case={
            key: sum(success(r, 0) for r in rows if r["case"] == key) for key in result["cases"]
        },
    )
    return result


def validate_geometry(data, groups, *, mandatory=False):
    facts = {k: geometry(v["observation"]) for k, v in data["cases"].items()}
    for arm, rows in groups.items():
        for row in rows:
            view = data["cases"][row["case"]]["observation"]
            validate_checks("required" if mandatory else arm, row["checks"], view, row["attempts"])
            if row["error"] == "NoSubmission" and row["attempts"]:
                raise ValueError("NoSubmission contradicts a recorded attempt")
            # A provider failure may stop the session before inspect_eco completes.
            calls = row["usage"]["tool_calls"]
            recorded = len(row["checks"]) + len(row["attempts"])
            if (recorded and calls != 1 + recorded) or (not recorded and calls > 1):
                raise ValueError("Unexpected number of completed ECO tools")
            for t in row["attempts"]:
                if passed(t) and conflicts(facts[row["case"]], t["decision"]):
                    raise ValueError("A passing grade contradicts measured geometry")
    return facts


def audit(data):
    groups = checked_groups(data, PROTOCOL, ARMS, design, lambda t, i, arm: reply(t, i, "feedback"))
    facts = validate_geometry(data, groups)
    return dict(
        arms={k: summarize_geometry(rows, facts) for k, rows in groups.items()},
        contrasts={
            f"{a}_to_{b}": contrast(groups[a], groups[b])
            for a, b in [("off", "optional"), ("off", "required"), ("optional", "required")]
        },
    )


def report(root, data, validate_only=False):
    try:
        stats = audit(data)
    except (TypeError, KeyError, AttributeError, IndexError, ArithmeticError, GEOSException) as exc:
        raise ValueError("Malformed preflight evidence") from exc
    if validate_only:
        return
    render(root, annotate(data, stats), stats, "preflight.html")


def annotate(data, stats):
    # Derived annotations are shown to the evaluator only after the sessions finish.
    facts = {k: geometry(v["observation"]) for k, v in data["cases"].items()}
    annotated = [
        dict(**r, flags=[conflicts(facts[r["case"]], t["decision"]) for t in r["attempts"]])
        for r in data["rows"]
    ]
    return dict(data, stats=stats, facts=facts, rows=annotated)
