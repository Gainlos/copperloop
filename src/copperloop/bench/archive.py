"""Strict repeat comparison of development submissions and archived engineering evidence."""

from collections import Counter

from ..blind.workorder import canonical, digest, parse
from ..transferlab.contract import need
from . import briefs, experiment, review

RESULTS = "da983458673d57380f2c17b317ba4c717d2b09b97b02a527036b4479da495c51"


def status(data, key):
    grades = [data["grades"][t]["status"] for t in data["links"][key].values()]
    if not grades:
        return "runtime_error" if "issue" in data["decisions"][key] else "referred"
    for value in ("unresolved", "physical_failure", "electrical_failure", "decoder_failure"):
        if value in grades:
            return value
    need(set(grades) == {"pass"}, "unexpected_grade")
    return "pass"


def equal(a, b, key):
    if key in a["decisions"] and canonical(a["decisions"][key]) != canonical(b["decisions"][key]):
        return False
    if a["links"][key] != b["links"][key]:
        return False
    return all(
        canonical(a["grades"][t]) == canonical(b["grades"][t]) for t in a["links"][key].values()
    )


def summarize(rows, mode):
    feasible = [
        rows[name + "/" + mode] for name in briefs.CASES if briefs.CASES[name][0] != "conflict"
    ]
    controls = [
        rows[name + "/" + mode] for name in briefs.CASES if briefs.CASES[name][0] == "conflict"
    ]
    confirmed = [r for r in feasible if r["credited"]]
    valid = [r for r in confirmed if r["initial"] == "pass"]
    failed = [r for r in confirmed if r["initial"] != "pass"]

    def count(gs, pred):
        return sum(bool(pred(r)) for r in gs)

    return dict(
        attempts=len(feasible),
        confirmed=len(confirmed),
        initial_pass=len(valid),
        initial_fail=len(failed),
        passed=count(confirmed, lambda r: r["status"] == "pass"),
        repaired=count(failed, lambda r: r["status"] == "pass"),
        regression=count(valid, lambda r: r["status"] != "pass"),
        changed_clean=count(valid, lambda r: r["changed"]),
        predicted_pass_rejected=count(
            confirmed,
            lambda r: r["status"] not in ("pass", "referred") and not r["predicted_failure"],
        ),
        predicted_fail_accepted=count(
            confirmed, lambda r: r["status"] == "pass" and r["predicted_failure"]
        ),
        changes=dict(Counter(field for r in confirmed for field in r["changed"])),
        decisions=dict(Counter(r["decision"] for r in confirmed)),
        statuses=dict(Counter(r["status"] for r in feasible)),
        effort={k: sum(r[k] for r in confirmed) for k in ("calls", "tests", "corners", "search")},
        conflict=[r["status"] for r in controls],
    )


def compare(folder, a, b):
    left, right = review.inspect(folder, a), review.inspect(folder, b)
    review.same(a["inputs"], b["inputs"])
    rows = {}
    for key in experiment.roster():
        case = key.split("/")[0]
        stable = equal(a, b, key) and equal(a, b, case) and left[key] == right[key]
        initial = status(a, case) if stable else "disputed"
        final = status(a, key) if stable else "disputed"
        ok = stable and not {"unresolved", "runtime_error"}.intersection((initial, final))
        obs = left[key] if stable else {}
        rows[key] = dict(obs, initial=initial, status=final, credited=ok)
    totals = dict(
        arms={m: summarize(rows, m) for m in briefs.MODES},
        carriers=1,
        drafts=len(briefs.CASES),
        feasible=9,
        conflicts=1,
        decisions_per_batch=len(rows),
        native_per_batch=[len(t["grades"]) for t in (a, b)],
        withheld=[k for k, v in rows.items() if not v["credited"]],
        runtime_errors=sum(r["status"] == "runtime_error" for r in rows.values()),
        unresolved=sum("unresolved" in (r["initial"], r["status"]) for r in rows.values()),
        budget_exhausted=sum(r.get("decision") == "budget_exhausted" for r in rows.values()),
        calibrated=all(v["credited"] for v in rows.values()),
        fresh_native=0,
        approvals=sum(r.get("approvals", 0) for r in rows.values()),
        model_calls=0,
        holdouts=0,
    )
    return dict(totals=totals, rows=rows)


def load(folder):
    files = {
        k: (folder / k).read_bytes()
        for k in ("protocol.json", "measurements.json", "repeat.json", "summary.json")
    }
    lock = (folder / "results.lock").read_bytes()
    need(
        digest(lock) == RESULTS and lock == canonical({k: digest(v) for k, v in files.items()}),
        "bench_lock",
    )
    report = compare(folder, parse(files["measurements.json"]), parse(files["repeat.json"]))
    need(canonical(report) == files["summary.json"], "bench_summary")
    return report
