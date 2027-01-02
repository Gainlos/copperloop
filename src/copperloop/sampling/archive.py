"""Keep unsuccessful starts, abstentions and disagreements in the denominator."""

from ..blind.workorder import canonical, digest, parse
from ..transferlab.contract import need
from . import contract, reference, review, study

RESULTS = "b92271bde1309cb82be1d5d53d94688b518944bae894a4bc798007dc1c5160dd"
REPAIRS = ("S1", "S2", "S3", "X")
WITHHELD = {"runtime_error", "unresolved", "disputed"}


def get(data, key):
    return [
        data["decisions"][key],
        {v: data["grades"][k] for v, k in data["assignments"][key].items()},
    ]


def describe(data, key):
    row, grades = get(data, key)
    if "issue" in row:
        return dict(status="runtime_error", issue=row["issue"])
    plan = row["submission"]
    result = dict(units=plan["work"]["used"], options=plan["work"]["options"])
    if not grades:
        return dict(result, status=plan["status"])
    states = {v: g["status"] for v, g in grades.items()}
    failed = [v for v in states.values() if v != "pass"]
    status = "unresolved" if "unresolved" in failed else (failed or ["pass"])[0]
    result.update(states=states, status=status, design=plan["design"], sites=plan["sites"])
    if all("measurement" in g for g in grades.values()):
        order = key.split("/")[0]
        _, _, start = contract.ORDERS[order]
        clock = grades["A"]["controller"]
        review.same(clock, grades["B"]["controller"])
        edits = sum(x != y for x, y in zip(plan["design"], contract.BASE[0], strict=True))
        moved = sum(x != y for x, y in zip(plan["sites"], contract.BASE[1:], strict=True))
        result.update(
            changed_clock=list(start) != clock["timing"],
            parts_changed=edits,
            sites_moved=moved,
            timing=clock["timing"],
            duration_us=clock["duration_us"],
            errors={v: g["measurement"]["max_error"] for v, g in grades.items()},
            margin=min(g["measurement"]["min_margin"] for g in grades.values()),
            max_abs_error=max(g["simulation"]["max_abs_error"] for g in grades.values())
            if status != "unresolved"
            else None,
        )
    return result


def arm(rows, mode):
    repairs = [rows[k + "/" + mode] for k in REPAIRS]
    credited = [r for r in repairs if r["credited"] and r["initial"] == "acquisition_failure"]
    passed = [r for r in credited if r["status"] == "pass"]
    return dict(
        attempts=len(repairs),
        passed=len(passed),
        not_passed=len(repairs) - len(passed),
        review=sum(r["status"] == "review" for r in credited),
        measured_failures=sum(r["status"] == "acquisition_failure" for r in credited),
        withheld=len(repairs) - len(credited),
        units=sum(r.get("units", 0) for r in repairs),
        unchanged_control=rows["S0/" + mode]["status"],
        infeasible_control=rows["S4/" + mode]["status"],
    )


def compare(folder, a, b):
    for data in (a, b):
        review.inspect(folder, data)
    review.same(a["inputs"], b["inputs"])
    rows = {}
    for key in study.roster():
        baseline = key.split("/")[0] + "/keep"
        stable = all(canonical(get(a, k)) == canonical(get(b, k)) for k in (key, baseline))
        start = describe(a, baseline)["status"] if stable else "disputed"
        row = describe(a, key) if stable else dict(status="disputed")
        rows[key] = dict(
            row, initial=start, credited=not WITHHELD.intersection((row["status"], start))
        )
    first = {k: rows[k + "/keep"]["status"] for k in contract.ORDERS}
    totals = dict(
        arms={mode: arm(rows, mode) for mode in study.MODES},
        carriers=1,
        fixtures=5,
        starts=6,
        repair_starts=len(REPAIRS),
        decisions_per_batch=len(rows),
        native_per_batch=[len(d["grades"]) for d in (a, b)],
        withheld=[k for k, r in rows.items() if not r["credited"]],
        runtime_errors=sum(r["status"] == "runtime_error" for r in rows.values()),
        unresolved=sum(r["status"] == "unresolved" for r in rows.values()),
        budget_exhausted=sum(r["status"] == "budget" for r in rows.values()),
        calibrated=all(r["credited"] for r in rows.values())
        and all(v == ("pass" if k == "S0" else "acquisition_failure") for k, v in first.items())
        and all(rows[k + "/joint"]["status"] == "pass" for k in REPAIRS)
        and rows["S4/joint"]["status"] == "review",
        fresh_native=0,
        model_calls=0,
    )
    return dict(totals=totals, rows=rows)


def verified(folder):
    files = {
        n: (folder / n).read_bytes()
        for n in ("protocol.json", "measurements.json", "repeat.json", "summary.json")
    }
    lock = (folder / "results.lock").read_bytes()
    need(
        digest(lock) == RESULTS and lock == canonical({k: digest(v) for k, v in files.items()}),
        "sampler_lock",
    )
    raw = parse(files["measurements.json"])
    report = compare(folder, raw, parse(files["repeat.json"]))
    need(canonical(report) == files["summary.json"], "sampler_summary")
    choices = (folder / "feasibility.json").read_bytes()
    need(
        digest(choices) == parse(files["protocol.json"])["docs"]["feasibility.json"],
        "feasibility_digest",
    )
    return report, raw, parse(choices)


def load(folder):
    return verified(folder)[0]


def explore(folder):
    review.pinned(folder)
    report = reference.explore()
    need(canonical(report) == (folder / "feasibility.json").read_bytes(), "feasibility")
    return report
