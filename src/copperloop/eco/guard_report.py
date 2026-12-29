"""Audit both the rejected proposals and the work that actually ran."""

from itertools import combinations

from shapely.errors import GEOSException

from .actions import passed
from .geometry_report import annotate, summarize_geometry, validate_geometry
from .guard import REJECTED, action_space, decision_schema
from .guard_study import ARMS, PROTOCOL, design
from .preflight import conflicts
from .report import render
from .study import reply
from .study_report import checked_groups, contrast, success


def summarize_guard(rows, facts):
    result = summarize_geometry(rows, facts)
    blocked = blocked_sessions = recovered = grades = 0
    next_legal = next_pass = next_submitted = opportunities = 0
    violation_sessions = recovered_after_conflict = 0
    for row in rows:
        trials = row["attempts"]
        flags = [conflicts(facts[row["case"]], t["decision"]) for t in trials]
        stops = [i for i, t in enumerate(trials) if t["issue"] == REJECTED]
        grades += sum(t["grade"] is not None for t in trials)
        if any(flags):
            violation_sessions += 1
            recovered_after_conflict += success(row)
        if stops:
            blocked_sessions += 1
            recovered += success(row)
        for i in stops:
            blocked += 1
            if row["replies"][i]["remaining"]:
                opportunities += 1
                if i + 1 < len(trials):
                    next_submitted += 1
                    next_legal += not flags[i + 1]
                    next_pass += passed(trials[i + 1])
    result.update(
        blocked=blocked,
        executed=result["submissions"] - blocked,
        graded=grades,
        build_failures=result["submissions"] - blocked - grades,
        conflict_sessions=violation_sessions,
        recovered_after_conflict=recovered_after_conflict,
        blocked_sessions=blocked_sessions,
        passed_after_block=recovered,
        correction_opportunities=opportunities,
        next_submitted=next_submitted,
        next_legal=next_legal,
        next_pass=next_pass,
    )
    return result


def audit(data):
    from .handoff import audit_handoffs, repair_design

    repair = "handoffs" in data["design"]
    groups = checked_groups(
        data,
        PROTOCOL,
        ARMS,
        repair_design if repair else design,
        lambda t, i, arm: reply(t, i + int(repair), "feedback"),
        guarded=True,
    )
    if repair:
        audit_handoffs(data)
    elif any("handoffs" in c for c in data["cases"].values()):
        raise ValueError("Unexpected historical inputs")
    facts = validate_geometry(data, groups, mandatory=True)
    return dict(
        arms={arm: summarize_guard(rows, facts) for arm, rows in groups.items()},
        contrasts={f"{a}_to_{b}": contrast(groups[a], groups[b]) for a, b in combinations(ARMS, 2)},
    )


def report(root, data, validate_only=False):
    try:
        stats = audit(data)
        if validate_only:
            return
        payload = annotate(data, stats)
        if "handoffs" in data["design"]:
            from .handoff import context, instruction

            payload["appendices"] = {
                key: {arm: instruction(context(entry)) for arm, entry in case["handoffs"].items()}
                for key, case in data["cases"].items()
            }
        payload["domains"] = {k: action_space(f) for k, f in payload["facts"].items()}
        payload["schemas"] = {k: decision_schema(f) for k, f in payload["facts"].items()}
    except (TypeError, KeyError, AttributeError, IndexError, ArithmeticError, GEOSException) as exc:
        raise ValueError("Malformed guard evidence") from exc
    render(root, payload, stats, "preflight.html")
