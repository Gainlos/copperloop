"""Offline checks and matched estimates for the ECO skill x feedback experiment."""

import re
from itertools import combinations
from statistics import mean

from shapely.errors import GEOSException

from .actions import passed
from .agent_report import audit_row
from .dataset import ORDERS, VERSION
from .report import render
from .study import ARMS, PROTOCOL, design, reply, schedule


def decision_key(attempt):
    """Ignore edit ordering only when it cannot affect sequential routing."""
    choice = attempt["decision"]
    if choice["review_net"]:
        return ("review", choice["review_net"])
    edits = [(e["net"], e["action"]) for e in choice["edits"]]
    if not all(a == "reroute" for _, a in edits):
        edits.sort()
    return tuple(edits)


def success(row, index=-1):
    return bool(row["attempts"] and passed(row["attempts"][index]))


def tokens(row):
    u = row["usage"]
    return u["input_tokens"] + u["output_tokens"]


def summarize(rows):
    first = sum(success(r, 0) for r in rows)
    winners = [r["attempts"][-1]["grade"] for r in rows if success(r)]
    reviews = sum(bool(g["review"]) for g in winners)
    attempts = [a for r in rows for a in r["attempts"]]
    requests = [a for a in attempts if a["decision"]["review_net"]]
    groups = {}
    for r in rows:
        groups.setdefault(r["case"], []).append(r)
    pairs = [
        (a["attempts"][0], b["attempts"][0])
        for g in groups.values()
        for a, b in combinations(g, 2)
        if a["attempts"] and b["attempts"]
    ]
    same = [(a, b) for a, b in pairs if decision_key(a) == decision_key(b)]
    return dict(
        n=len(rows),
        first=first,
        passed=len(winners),
        recovered=len(winners) - first,
        repairs=len(winners) - reviews,
        reviews=reviews,
        review_requests=len(requests),
        false_reviews=sum(not passed(a) for a in requests),
        false_review_sessions=sum(
            any(t["decision"]["review_net"] and not passed(t) for t in r["attempts"]) for r in rows
        ),
        tokens=sum(map(tokens, rows)),
        submissions=len(attempts),
        seconds=round(sum(r["usage"]["elapsed_seconds"] for r in rows), 2),
        errors=sum(r["error"] is not None for r in rows),
        build_failures=sum(a["grade"] is None for a in attempts),
        score=round(sum(g["score"] for g in winners) / len(rows), 3),
        perfect=sum(all(map(success, g)) for g in groups.values()),
        agreement=len(same),
        agreement_passed=sum(passed(a) and passed(b) for a, b in same),
        agreement_failed=sum(not passed(a) and not passed(b) for a, b in same),
        initial_false_reviews=sum(
            bool(r["attempts"] and r["attempts"][0]["decision"]["review_net"]) and not success(r, 0)
            for r in rows
        ),
        input_tokens=sum(r["usage"]["input_tokens"] for r in rows),
        output_tokens=sum(r["usage"]["output_tokens"] for r in rows),
        pairs=len(pairs),
        cases={k: sum(map(success, g)) for k, g in groups.items()},
    )


def contrast(a, b):
    """Pair by work order and repetition. Rows are independent live sessions."""
    left = {(r["case"], r["repeat"]): r for r in a}
    right = {(r["case"], r["repeat"]): r for r in b}
    pairs = [(left[k], right[k]) for k in left]
    deltas = [int(success(y)) - int(success(x)) for x, y in pairs]
    return dict(
        n=len(pairs),
        wins=deltas.count(1),
        losses=deltas.count(-1),
        ties=deltas.count(0),
        first_pp=round(100 * mean(int(success(y, 0)) - int(success(x, 0)) for x, y in pairs), 3),
        final_pp=round(100 * mean(deltas), 3),
        tokens_per_session=round(mean(tokens(y) - tokens(x) for x, y in pairs), 2),
    )


def checked_groups(data, protocol, arms, definition, response, *, guarded=False):
    plan = data["design"]
    keys = plan["cases"]
    repeats = plan["repeats"]
    if (
        data["protocol"] != protocol
        or data["dataset"] != VERSION
        or not re.fullmatch(r"deepseek:[\w.\-]+", data["model"])
        or not isinstance(data["kicad"], str)
        or type(repeats) is not int
        or not 2 <= repeats <= 8
        or not keys
        or len(set(keys)) != len(keys)
        or set(keys) != set(data["cases"])
        or not set(keys) <= ORDERS.keys()
        or plan != definition(keys, repeats)
    ):
        raise ValueError("Unexpected ECO study design")
    groups = {k: [] for k in arms}
    for (key, number, arm), row in zip(schedule(keys, repeats, arms), data["rows"], strict=True):
        if (row["case"], row["repeat"], row["arm"]) != (key, number, arm) or type(
            row["repeat"]
        ) is not int:
            raise ValueError("Missing, reordered or duplicated ECO study run")
        case = data["cases"][key]
        audit_row(
            dict(**row, order=case["order"], observation=case["observation"]),
            policy=arm if guarded else None,
        )
        if row["replies"] != [response(t, i, arm) for i, t in enumerate(row["attempts"], 1)]:
            raise ValueError("Feedback inconsistent with experimental arm or grade")
        groups[arm].append(row)
    return groups


def audit(data):
    groups = checked_groups(data, PROTOCOL, ARMS, design, reply)
    contrasts = {
        f"{a}_to_{b}": contrast(groups[a], groups[b])
        for a, b in [
            ("base", "feedback"),
            ("skill", "both"),
            ("base", "skill"),
            ("feedback", "both"),
            ("base", "both"),
        ]
    }
    arms = {k: summarize(v) for k, v in groups.items()}

    # Average the two balanced contrasts over the other factor.
    def marginal(field):
        a, b, c, d = (arms[k][field] for k in ARMS)
        n = arms["base"]["n"]
        return dict(
            feedback=round(50 * ((b - a) + (d - c)) / n, 3),
            skill=round(50 * ((c - a) + (d - b)) / n, 3),
            interaction=round(100 * ((d - c) - (b - a)) / n, 3),
        )

    return dict(
        arms=arms, contrasts=contrasts, first_pp=marginal("first"), final_pp=marginal("passed")
    )


def report(root, data, validate_only=False):
    try:
        stats = audit(data)
    except (TypeError, KeyError, IndexError, AttributeError, ArithmeticError, GEOSException) as exc:
        raise ValueError("Malformed ECO study archive") from exc
    if not validate_only:
        render(root, {**data, "stats": stats}, stats, "study.html")
