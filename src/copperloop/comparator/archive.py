"""Separate evidence for assembly fidelity, mandatory substitution and settled behavior."""

from ..blind.workorder import canonical, digest, parse
from ..transferlab.contract import need
from . import controls, orders, reference, review, study

RESULTS = "8d1ffa034e6a93a95c73d4ee74bfd9b70f963aee7c4808c02c0356fa0565cd1d"
WITHHELD = {"disputed", "unresolved", "runtime_error"}


def status(record, tags, part=orders.TARGET):
    if record["status"] != "measured":
        return record["status"]
    if record["physical"]["design"][0] != part:
        return "wrong_part"
    states = [record["responses"][k]["status"] for k in tags]
    if "unresolved" in states:
        return "unresolved"
    return "pass" if all(v == "pass" for v in states) else "functional_failure"


def evidence(data, key):
    row = data["decisions"].get(key)
    item = data["assignments"].get(key)
    receipt = data["grades"][item["submitted"]] if item else None
    return row, item, receipt


def describe(data, key):
    row, item, record = evidence(data, key)
    result = {}
    if row:
        if "issue" in row:
            return dict(status="runtime_error", issue=row["issue"])
        plan = row["submission"]
        result.update(units=plan["work"]["used"], searched=plan["work"]["candidates"])
        if plan["status"] != "proposed":
            return dict(result, status=plan["status"])
        result["predicted"] = plan["diagnostics"]["predicted_pass"]
    labels = item["loads"]
    final = status(record, labels, orders.INITIAL[0] if key == "factory" else orders.TARGET)
    result.update(status=final, submitted=item["submitted"], fixtures=labels)
    if record["status"] != "measured":
        return dict(result, issue=record.get("issue") or record["physical"]["issue"])
    design = record["physical"]["design"]
    result.update(
        design=design,
        resistor_edits=sum(x != y for x, y in zip(design[1:], orders.INITIAL[1:], strict=True)),
    )
    details = {}
    for tag in labels:
        r = record["responses"][tag]
        checks = r["model"]["checks"]
        details[tag] = dict(
            status=r["status"],
            failed=sorted(k for k, v in checks.items() if not v),
            count=r["model"]["count"],
            bounds=r["model"]["bounds"],
            verification=r["simulation"]["status"],
        )
    return dict(result, details=details)


def calibration(rows):
    if not all(rows[k]["status"] == v for k, v in controls.EXPECTED.items()):
        return False

    def failed(k):
        return rows[k]["details"]["normal"]["failed"]

    return (
        "high" in failed("open_output")
        and "high" in failed("too_weak")
        and failed("too_strong") == ["sink"]
        and rows["left_only"]["details"]["left"]["status"] == "pass"
        and rows["right_only"]["details"]["eco"]["status"] == "pass"
    )


def summarize(rows, mode, ok):
    feasible = [rows[k + "/" + mode] for k in orders.FEASIBLE]
    passed = [r for r in feasible if ok and r["status"] == "pass"]
    return dict(
        scheduled=len(feasible),
        passed=len(passed),
        not_passed=len(feasible) - len(passed),
        human_review=sum(r["status"] == "review" for r in feasible),
        functional_rejections=sum(r["status"] == "functional_failure" for r in feasible),
        predicted_pass_rejected=sum(
            r["status"] == "functional_failure" and r.get("predicted") is True for r in feasible
        ),
        units=sum(r.get("units", 0) for r in feasible),
        resistor_edits_accepted=sum(r["resistor_edits"] for r in passed),
        conflicts={
            k: rows[k + "/" + mode]["status"] for k in orders.ORDERS if k not in orders.FEASIBLE
        },
    )


def compare(folder, a, b):
    for data in (a, b):
        review.inspect(folder, data)
    review.same(a["inputs"], b["inputs"])
    rows = {}
    for key in [*study.roster(), *controls.EXPECTED]:
        if canonical(evidence(a, key)) != canonical(evidence(b, key)):
            rows[key] = dict(status="disputed")
        else:
            rows[key] = describe(a, key)
    verified = calibration(rows)
    unavailable = [k for k, r in rows.items() if r["status"] in WITHHELD]
    ok = (
        verified
        and not unavailable
        and all(
            rows[k + "/replace"]["status"] == "functional_failure"
            and rows[k + "/joint"]["status"] == ("pass" if k in orders.FEASIBLE else "review")
            for k in orders.ORDERS
        )
    )
    totals = dict(
        arms={m: summarize(rows, m, verified) for m in orders.MODES},
        boards=1,
        feasible=len(orders.FEASIBLE),
        conflicts=len(orders.ORDERS) - len(orders.FEASIBLE),
        decisions_per_batch=len(study.roster()),
        controls=len(controls.EXPECTED),
        controls_passed=verified,
        native_per_batch=[len(r["grades"]) for r in (a, b)],
        load_checks_per_batch=[
            sum(len(g.get("responses", {})) for g in r["grades"].values()) for r in (a, b)
        ],
        withheld=unavailable,
        calibrated=ok,
        runtime_errors=sum(r["status"] == "runtime_error" for r in rows.values()),
        unresolved=sum(r["status"] == "unresolved" for r in rows.values()),
        budget_exhausted=sum(r["status"] == "budget" for r in rows.values()),
        model_calls=0,
        holdouts=0,
        fresh_native=0,
    )
    return dict(totals=totals, rows=rows)


def verified(folder):
    files = {
        k: (folder / k).read_bytes()
        for k in ("protocol.json", "measurements.json", "repeat.json", "summary.json")
    }
    lock = (folder / "results.lock").read_bytes()
    need(
        digest(lock) == RESULTS and lock == canonical({k: digest(v) for k, v in files.items()}),
        "comparator_lock",
    )
    first = parse(files["measurements.json"])
    report = compare(folder, first, parse(files["repeat.json"]))
    need(canonical(report) == files["summary.json"], "comparator_summary")
    grid = (folder / "grid.json").read_bytes()
    need(digest(grid) == parse(files["protocol.json"])["docs"]["grid.json"], "grid_lock")
    return report, first, parse(grid)


def explore(folder):
    review.pinned(folder)
    grid = reference.study()
    need(canonical(grid) == (folder / "grid.json").read_bytes(), "catalog_replay")
    return grid
