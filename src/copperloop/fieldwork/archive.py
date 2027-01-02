"""Reconcile only exact replays and retain disagreement in the denominator."""

from collections import Counter

from ..blind.workorder import canonical, digest, parse
from ..transferlab import archive as historic
from ..transferlab.contract import JOBS, need
from . import region, study, verification

RESULTS = "895f1574e180abd9d7717b4316e5ce98822d74e5183b6d77c61df4631f9436cb"


def compare(folder, a, b):
    historic.load(folder.parent / "v47")
    left, right = verification.inspect(folder, a), verification.inspect(folder, b)
    need(canonical(a["inputs"]) == canonical(b["inputs"]), "input_mismatch")
    rows = {}
    for key in study.roster():
        same = all(
            canonical(frame[key]) == canonical(other[key])
            for frame, other in (
                (a["decisions"], b["decisions"]),
                (a["grades"], b["grades"]),
                (left, right),
            )
        )
        row = dict(left[key], identical=same)
        if not same:
            row.update(
                status="disputed",
                reason="record_drift",
                observed=[left[key]["status"], right[key]["status"]],
            )
        rows[key] = row

    pairs = {}
    for job in JOBS:
        full, masked, moved = [job + "/" + arm for arm in study.ARMS]

        def plan(key):
            return (
                a["decisions"][key].get("submission", {}).get("channels")
                if rows[key]["identical"]
                else None
            )

        old, hidden, shifted = map(plan, (full, masked, moved))
        obstruction = region.obstruction(job, old) if old else None
        unchanged = region.inspect(job, old, obstruction) if old else None
        if old:
            need(not unchanged["clear"] and "TP701" in unchanged["contacts"], "counterfactual_open")
        pairs[job] = dict(
            masked_changed=old != hidden if old and hidden else None,
            unchanged_blocked=not unchanged["clear"] if unchanged else None,
            counterfactual=unchanged,
            moved=old != shifted if old and shifted else None,
            full=rows[full]["status"],
            masked=rows[masked]["status"],
            obstacle=rows[moved]["status"],
        )
    totals = dict(
        orders=len(JOBS),
        projects=len(a["inputs"]["sources"]),
        attempts=len(rows),
        submitted=sum(x["submitted"] for x in rows.values()),
        passes=sum(x["status"] == "pass" for x in rows.values()),
        statuses=dict(Counter(x["status"] for x in rows.values())),
        by_arm={
            arm: dict(Counter(row["status"] for k, row in rows.items() if k.endswith("/" + arm)))
            for arm in study.ARMS
        },
        identical=canonical(a) == canonical(b),
        queries=sum(x["queries"] for x in rows.values()),
        peak_frame=max(x["peak_frame"] for x in rows.values()),
        changed_by_mask=sum(v["masked_changed"] is True for v in pairs.values()),
        surviving_moves=sum(v["moved"] is True and v["obstacle"] == "pass" for v in pairs.values()),
        model_calls=0,
        holdouts=0,
    )
    return dict(totals=totals, pairs=pairs, rows=rows)


def load(folder):
    raw = {
        k: (folder / k).read_bytes()
        for k in ("protocol.json", "measurements.json", "repeat.json", "summary.json")
    }
    lock = (folder / "results.lock").read_bytes()
    need(
        digest(lock) == RESULTS and lock == canonical({k: digest(v) for k, v in raw.items()}),
        "archive_lock",
    )
    report = compare(folder, parse(raw["measurements.json"]), parse(raw["repeat.json"]))
    need(canonical(report) == raw["summary.json"], "replay_drift")
    return report
