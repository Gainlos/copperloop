"""Evidence attached to frozen sessions. Never assign intent from a missing action."""

from collections import Counter

from . import comparison_audit
from .audit import require
from .matrix import schedule


def failures(grade):
    return sorted(k for k, passed in grade.get("checks", {}).items() if not passed)


def counts(values):
    return dict(sorted(Counter(values).items()))


def _omission(data, item):
    model = item["model"]
    if model not in data["plan"]["controls"] and model not in data["admission"]["admitted"]:
        return "preflight"
    return data["stopped"].get(model) or data["global_reason"] or "unknown"


def _interruption(row):
    # An earlier response may also have hit a limit. Only classify the terminal
    # failure if the transport has a final response with no corresponding action.
    logs = row.get("transport", [])
    if len(logs) > len(row["events"]):
        if logs[-1]["http"] != 200:
            return "http_error"
        if logs[-1]["stop"] == "max_tokens":
            return "output_limit"
    return "runtime_unknown"


def _paired_entry(index, row, limit):
    path = f"/rows/{index}"
    actions = []
    attempts = []
    for j, event in enumerate(row["events"]):
        action = dict(tool=event["tool"], args=event["args"], source=f"{path}/events/{j}")
        actions.append(action)
        if event["tool"] != "submit":
            continue
        n = len(attempts)
        grade = row["attempts"][n]
        metrics = grade["metrics"]
        attempts.append(
            dict(
                source=f"{path}/attempts/{n}",
                action=j + 1,
                outcome=grade["outcome"],
                failed_checks=failures(grade),
                gap_limit_mm=limit,
                metrics=metrics,
                errors=grade.get("errors"),
                opens=grade.get("opens"),
                feedback=event["reply"],
            )
        )

    status = row["status"]
    reason = attempts[-1]["outcome"] if attempts else "no_submission"
    if status == "runtime_error":
        reason = _interruption(row)
    return dict(
        source=path,
        status=status,
        reason=reason,
        submitted=bool(attempts),
        actions=actions,
        attempts=attempts,
        usage={k: row[k] for k in ("elapsed_s", "input_tokens", "output_tokens", "map_chars")},
        transport=row.get("transport", []),
    )


def _paired_totals(entries):
    runs = [e for e in entries if e["status"] != "unrun"]
    attempts = [a for r in runs for a in r["attempts"]]
    return dict(
        planned=len(entries),
        observed=len(runs),
        unrun=len(entries) - len(runs),
        submitted=sum(r["submitted"] for r in runs),
        statuses=counts(r["status"] for r in runs),
        terminal_reasons=counts(r["reason"] for r in runs),
        omissions=counts(r["reason"] for r in entries if r["status"] == "unrun"),
        attempts=len(attempts),
        outcomes=counts(a["outcome"] for a in attempts),
    )


def paired(data):
    """Recover missing cells from the frozen manifest, never by row position alone."""
    comparison_audit.validate(data)
    plan = data["plan"]
    starts = sorted(j for j in data["journal"] if j > 0)
    observed = dict(zip(starts, enumerate(data["rows"]), strict=True))
    entries = []
    for slot, item in enumerate(schedule(plan), 1):
        group = "control" if item["arm"] in plan["controls"] else "model"
        if slot in observed:
            index, row = observed[slot]
            details = _paired_entry(index, row, data["boards"][item["task"]]["gap_limit_mm"])
        else:
            details = dict(
                source=None,
                status="unrun",
                reason=_omission(data, item),
                submitted=None,
                actions=[],
                attempts=[],
                usage=None,
                transport=[],
            )
        entries.append(dict(slot=slot, group=group, **item, **details))
    summary = {
        g: _paired_totals([e for e in entries if e["group"] == g]) for g in ("control", "model")
    }
    for group in summary.values():
        require(group["observed"] == sum(group["statuses"].values()), "session denominator")
    return dict(kind="paired", protocol=plan["protocol"], summary=summary, entries=entries)
