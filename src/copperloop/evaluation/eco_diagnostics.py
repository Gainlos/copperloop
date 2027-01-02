"""Trace ECO results to submitted decisions, measured checks and visible feedback."""

from collections import defaultdict
from itertools import pairwise

from ..eco import preflight, study, study_report
from ..eco.actions import Decision
from .audit import require
from .diagnostics import counts, failures


def _attempt(trial, feedback, path):
    grade = trial["grade"]
    details = dict(source=path, decision=trial["decision"], feedback=feedback, issue=trial["issue"])
    if grade is None:
        # study_report has already validated both the operation and the named net.
        issue = trial["issue"]
        reason = (
            "extension_unavailable" if issue.startswith("No collinear extension on ") else "no_path"
        )
        return dict(**details, outcome=reason, failed_checks=None, measurements=None)

    failed = failures(grade)
    if grade["review"]:
        outcome = "review_accepted" if grade["passed"] else "review_rejected"
    elif grade["passed"]:
        outcome = "repair_passed"
    else:
        outcome = failed[0] if len(failed) == 1 else "multiple_checks"
    measured = {k: grade[k] for k in ("errors", "unconnected", "outside_mm2", "score")}
    measured["disconnected"] = sorted(k for k, v in grade["routes"].items() if not v["connected"])
    return dict(**details, outcome=outcome, failed_checks=failed, measurements=measured)


def _change(before, after):
    old = before["decision"]
    new = after["decision"]
    if study_report.decision_key(before) == study_report.decision_key(after):
        return "equivalent"
    if old["review_net"] or new["review_net"]:
        return "to_review" if new["review_net"] else "to_edit"
    actions = {e["net"]: e["action"] for e in old["edits"]}
    if all(actions[e["net"]] == e["action"] for e in new["edits"]):
        return "route_order"
    return "edit"


def _session(data, index, row):
    source = f"/rows/{index}"
    attempts = [
        _attempt(a, reply, f"{source}/attempts/{j}")
        for j, (a, reply) in enumerate(zip(row["attempts"], row["replies"], strict=True))
    ]
    for a, b in pairwise(attempts):
        b["change"] = _change(a, b)
    if row["error"] is not None:
        status = "runtime_error"
    elif study_report.success(row):
        status = "passed"
    elif len(attempts) == data["design"]["limit"]:
        status = "budget_exhausted"
    else:
        # There is no terminal message or explicit reason in the historical log.
        status = "stopped_early"
    return dict(
        source=source,
        task=row["case"],
        project=data["cases"][row["case"]]["order"]["board"],
        arm=row["arm"],
        repeat=row["repeat"],
        usage=row["usage"],
        status=status,
        error=row["error"],
        attempts=attempts,
        first=attempts[0]["outcome"] if attempts else None,
        reason=attempts[-1]["outcome"] if attempts else None,
        accepted=study_report.success(row),
        recovered=study_report.success(row) and not study_report.success(row, 0),
    )


def _totals(entries):
    attempts = [a for e in entries for a in e["attempts"]]
    return dict(
        sessions=len(entries),
        accepted=sum(e["accepted"] for e in entries),
        first_pass=sum(
            bool(e["attempts"] and e["attempts"][0]["feedback"]["passed"]) for e in entries
        ),
        recovered=sum(e["recovered"] for e in entries),
        statuses=counts(e["status"] for e in entries),
        submissions=len(attempts),
        graded=sum(a["measurements"] is not None for a in attempts),
        build_failures=sum(a["measurements"] is None for a in attempts),
        outcomes=counts(a["outcome"] for a in attempts),
        failed_checks=counts(k for a in attempts for k in a["failed_checks"] or []),
        changes=counts(a["change"] for a in attempts if "change" in a),
    )


def _recovery(entries):
    """The unit is a session with a failed first attempt, never a failed check."""
    groups = defaultdict(list)
    for row in entries:
        if row["attempts"] and not row["attempts"][0]["feedback"]["passed"]:
            groups[row["first"]].append(row)
    return {
        reason: dict(
            sessions=len(rows),
            recovered=sum(e["recovered"] for e in rows),
            by_task=counts(e["task"] for e in rows),
            final_outcomes=counts(e["reason"] for e in rows),
        )
        for reason, rows in sorted(groups.items())
    }


def _feedback_pairs(entries):
    """Keep comparisons paired by order, repetition and Skill, with board sensitivity."""
    groups = defaultdict(dict)
    for e in entries:
        groups[e["task"], e["repeat"], e["arm"] in ("skill", "both")][study.detailed(e["arm"])] = e
    pairs = []
    for (task, repeat, skill), pair in sorted(groups.items()):
        a, b = pair[False], pair[True]
        pairs.append(
            dict(
                task=task,
                project=a["project"],
                repeat=repeat,
                skill=skill,
                basic=a["source"],
                detailed=b["source"],
                first_delta=int(b["accepted"] and not b["recovered"])
                - int(a["accepted"] and not a["recovered"]),
                final_delta=int(b["accepted"]) - int(a["accepted"]),
            )
        )

    def contrast(rows):
        n = len(rows)
        return dict(
            pairs=n,
            wins=sum(p["final_delta"] == 1 for p in rows),
            losses=sum(p["final_delta"] == -1 for p in rows),
            ties=sum(p["final_delta"] == 0 for p in rows),
            first_pp=round(100 * sum(p["first_delta"] for p in rows) / n, 3),
            final_pp=round(100 * sum(p["final_delta"] for p in rows) / n, 3),
        )

    boards = sorted({p["project"] for p in pairs})
    return dict(
        pooled=contrast(pairs),
        by_project={b: contrast([p for p in pairs if p["project"] == b]) for b in boards},
        excluding_project={
            b: contrast([p for p in pairs if p["project"] != b]) for b in boards if len(boards) > 1
        },
        matches=pairs,
    )


def _screen_counts(attempts):
    buckets = {
        name: 0 for name in ("flagged_failure", "flagged_pass", "missed_failure", "clear_pass")
    }
    misses = []
    for attempt in attempts:
        passed = attempt["feedback"]["passed"]
        if attempt["retrospective_conflicts"]:
            buckets["flagged_pass" if passed else "flagged_failure"] += 1
        elif passed:
            buckets["clear_pass"] += 1
        else:
            buckets["missed_failure"] += 1
            misses.append(attempt)
    return dict(
        n=sum(buckets.values()),
        **buckets,
        missed_outcomes=counts(a["outcome"] for a in misses),
        missed_sources=[a["source"] for a in misses],
        wrong_block_sources=[
            a["source"]
            for a in attempts
            if a["retrospective_conflicts"] and a["feedback"]["passed"]
        ],
    )


def _screen(entries, tasks):
    """Reapply public geometry to old decisions. Do not alter what the model saw."""
    distinct = {}
    attempts = []
    for entry in entries:
        task = entry["task"]
        for a in entry["attempts"]:
            decision = a["decision"]
            a["retrospective_conflicts"] = preflight.conflicts(tasks[task]["geometry"], decision)
            attempts.append(a)
            # Use exactly the native replay key, including edit order. Repeats
            # and the feedback regime change the conversation, not the board.
            key = task, Decision.model_validate(decision).model_dump_json()
            first = distinct.setdefault(key, a)
            a["first_occurrence"] = first["source"]
            require(
                all(
                    a[k] == first[k] for k in ("measurements", "failed_checks", "issue", "outcome")
                ),
                "inconsistent evidence for repeated ECO decision",
            )
    return dict(
        submissions=_screen_counts(attempts),
        distinct_decisions=_screen_counts(distinct.values()),
    )


def eco(data):
    stats = study_report.audit(data)
    entries = [_session(data, i, row) for i, row in enumerate(data["rows"])]
    arms = {a: _totals([r for r in entries if r["arm"] == a]) for a in study.ARMS}
    for arm, totals in arms.items():
        previous = stats["arms"][arm]
        require(
            totals["accepted"] == previous["passed"]
            and totals["recovered"] == previous["recovered"]
            and totals["build_failures"] == previous["build_failures"],
            "ECO submission accounting",
        )
    tasks = {}
    for key, case in data["cases"].items():
        tasks[key] = dict(
            order=case["order"],
            geometry=preflight.geometry(case["observation"]),
        )
    screening = _screen(entries, tasks)
    return dict(
        kind="eco",
        screening=screening,
        protocol=study.PROTOCOL,
        model=data["model"],
        summary=_totals(entries),
        by_arm=arms,
        recovery=_recovery(entries),
        feedback_contrast=_feedback_pairs(entries),
        tasks=tasks,
        entries=entries,
    )
