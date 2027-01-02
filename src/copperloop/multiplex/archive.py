"""Strict offline comparison of two independently collected development batches."""

from collections import Counter

from ..blind.workorder import canonical, digest, parse
from ..transferlab.contract import need
from . import study, validation

RESULTS = "d5d19b08ce14de1b87eb149791bc95442536accc5aa0ab5d5f1e9d144d8fb1d5"


def assembly(identity, record):
    pcb = record.get("physical", {})
    measured = record.get("measurement", {})
    corners = measured.get("endpoint", {})
    sim = record.get("simulation", {})
    return dict(
        key=identity,
        status=record["status"],
        failures=[k for k, ok in pcb.get("checks", {}).items() if not ok]
        + corners.get("failures", [])
        + (["thresholds"] if record["status"] == "decoder_failure" else []),
        extra_pf=record.get("extra_pf"),
        site=pcb.get("site"),
        track_mm=pcb.get("geometry", {}).get("track_mm"),
        slack=measured.get("bounds", {}).get("min_slack"),
        decoder=record.get("decoder_margins"),
        corners=corners.get("corner_count", 0),
        ngspice=sim.get("case_count", 0),
    )


def same_item(a, b, key):
    if canonical(a["decisions"][key]) != canonical(b["decisions"][key]):
        return False
    left = a["assignments"][key]
    return left == b["assignments"][key] and all(
        canonical(a["grades"][k]) == canonical(b["grades"][k]) for k in (left or {}).values()
    )


def outcome(data, key):
    entry = data["decisions"][key]
    if "issue" in entry:
        return dict(status="runtime_error")
    plan = entry["submission"]
    base = dict(work=plan["work"]["used"])
    if plan["status"] == "no_candidate":
        return dict(base, status="abstained", reason=plan["reason"])
    if plan["status"] == "budget_exhausted":
        return dict(base, status="budget_exhausted")
    tags = data["assignments"][key]
    if not tags:
        return dict(base, status="invalid")
    records = {k: assembly(v, data["grades"][v]) for k, v in tags.items()}
    status = {r["status"] for r in records.values()}
    result = dict(
        base,
        assemblies=records,
        design=plan["design"],
        thresholds=plan["thresholds"],
        cost=plan["cost"],
    )
    if "unresolved" in status:
        return dict(result, status="unresolved")
    if "physical_failure" in status:
        return dict(result, status="physical_failure")
    result.update(
        track_mm=round(sum(r["track_mm"] for r in records.values()), 6),
        margin=round(min(r["slack"] for r in records.values()), 12),
    )
    for tag in ("electrical_failure", "decoder_failure"):
        if tag in status:
            return dict(result, status=tag)
    need(status == {"pass"} and key.split("/")[0] != "conflict", "impossible_pass")
    return dict(result, status="pass")


def compare(folder, a, b):
    first, second = validation.inspect(folder, a), validation.inspect(folder, b)
    validation.same(a["inputs"], b["inputs"], "environment_change")
    controls = {}
    for label, k in a["controls"].items():
        controls[label] = (
            first[label]
            and second[label]
            and canonical(a["grades"][k]) == canonical(b["grades"][k])
        )
    changed = [k for k in study.roster() if not same_item(a, b, k)]
    withheld = [k for k, ok in controls.items() if not ok]
    rows = {}
    for key in study.roster():
        if key in changed or withheld:
            rows[key] = dict(status="disputed" if key in changed else "uncalibrated")
        else:
            rows[key] = outcome(a, key)
    counts = Counter(v["status"] for v in rows.values())
    solved = {}
    refusals = {}
    for arm in study.MODES:
        solved[arm] = sum(
            rows[k + "/" + arm]["status"] == "pass" for k in study.ORDERS if k != "conflict"
        )
        refusals[arm] = rows["conflict/" + arm]["status"] == "abstained"
    grades = a["grades"]
    totals = dict(
        development_carriers=1,
        batches=2,
        decisions_per_batch=len(rows),
        native_per_batch=[len(data["grades"]) for data in (a, b)],
        nodal_corners_first=sum(
            r.get("measurement", {}).get("endpoint", {}).get("corner_count", 0)
            for r in grades.values()
        ),
        spice_cases_first=sum(
            r.get("simulation", {}).get("case_count", 0) for r in grades.values()
        ),
        feasible_per_strategy=len(study.ORDERS) - 1,
        delivered=solved,
        conflict_abstentions=refusals,
        controls_confirmed=sum(controls.values()),
        controls=len(controls),
        disputed=changed,
        failed_controls=withheld,
        statuses=dict(counts),
        runtime_errors=counts["runtime_error"],
        budget_exhausted=counts["budget_exhausted"],
        unresolved=counts["unresolved"],
        calibrated=not withheld
        and not changed
        and counts["unresolved"] == 0
        and counts["runtime_error"] == 0,
        model_calls=0,
        holdouts=0,
        fresh_native=0,
    )
    return dict(totals=totals, rows=rows, controls=controls)


def load(folder, *, with_data=False):
    files = {
        k: (folder / k).read_bytes()
        for k in ("protocol.json", "measurements.json", "repeat.json", "summary.json")
    }
    lock = (folder / "results.lock").read_bytes()
    need(
        digest(lock) == RESULTS and lock == canonical({k: digest(v) for k, v in files.items()}),
        "multiplex_lock",
    )
    first = parse(files["measurements.json"])
    report = compare(folder, first, parse(files["repeat.json"]))
    need(canonical(report) == files["summary.json"], "multiplex_summary")
    return (report, first) if with_data else report
