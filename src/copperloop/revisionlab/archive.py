"""Keep strict and contact-equivalent evidence separate. Refusals remain in the denominator."""

from collections import Counter
from copy import deepcopy

from ..blind.workorder import canonical, digest, parse
from ..fieldwork import archive as previous
from ..transferlab.contract import JOBS, need
from . import study, verification

RESULTS = "ee48358ff13706d4d37e9643d000db90f293ad5050af4f0a144c3b54e9358a31"


def bundle(data, key, name, options=None):
    """A paired observation inherits any drift in the original draft or its grade."""
    fingerprint = data["links"][key]
    selected = data["links"].get(name)
    records = {
        k: deepcopy(data["grades"][k])
        for k in {fingerprint, selected}
        if k and k != "invalid_delivery"
    }
    scan = deepcopy(data["scans"][key])
    if options:
        if scan["status"] == "observed":
            scan["evidence"] = verification.diagnose(scan["saved"], scan["evidence"], options)
        row = records[fingerprint]
        if row["status"] == "physical_failure":
            after = row["physical"]["after"]
            after["diagnostics"] = verification.diagnose(
                after["saved"], after["diagnostics"], options
            )
    return canonical(
        dict(
            scan=scan,
            original=fingerprint,
            proposal=selected,
            decision=data["decisions"][name],
            grades=records,
        )
    )


def aggregate(rows):
    attempted = len(rows)
    passed = [row for row in rows if row["status"] == "pass"]
    stable = [row for row in rows if row["equivalent"]]
    submitted = [row for row in stable if row["submitted"]]
    failures = [row for row in stable if row["initial"] == "physical_failure"]
    clean = [row for row in stable if row["initial"] == "pass"]
    return dict(
        attempts=attempted,
        submitted=len(submitted),
        passes=len(passed),
        clean=len(clean),
        damaged=len(failures),
        repaired=sum(x["status"] == "pass" for x in failures),
        clean_not_passed=sum(x["status"] != "pass" for x in clean),
        clean_changed=sum(x["action"] == "revised" for x in clean),
        values_changed=sum(bool(x["values"]) for x in submitted),
        outside_changed=sum(bool(x["outside"]) for x in submitted),
        statuses=dict(Counter(x["status"] for x in rows)),
        queries=sum(x["queries"] for x in rows),
        steps=sum(x.get("steps", 0) for x in rows),
        wire_bytes=sum(x.get("wire_bytes", 0) for x in rows),
        successful_lead_mm=round(sum(x["lead_mm"] for x in passed), 6),
        successful_vias=sum(x["vias"] for x in passed),
    )


def compare(folder, first, second):
    previous.load(folder.parent / "v51")
    a, start, ca, options = verification.inspect(folder, first)
    b, end, cb, _ = verification.inspect(folder, second)
    verification.same(first["inputs"], second["inputs"], "different_inputs")
    rows = {}
    controls = {}
    for name, (key, _arm, fault) in study.roster().items():
        strict = bundle(first, key, name) == bundle(second, key, name)
        same = strict or bundle(first, key, name, options.get(key)) == bundle(
            second, key, name, options.get(key)
        )
        consistent = ca[key] is not False and cb[key] is not False
        agrees = (
            same
            and consistent
            and canonical(a[name]) == canonical(b[name])
            and start[key] == end[key]
        )
        row = dict(a[name], initial=start[key], identical=strict, equivalent=agrees)
        if not agrees:
            row.update(
                status="disputed",
                reason="record_drift" if not same else "scan_drift",
                observed=[a[name]["status"], b[name]["status"]],
            )
        if fault:
            ok = row["status"] == "declined" and not row["submitted"] and row["queries"] == 2
            controls[name] = dict(row, safe=ok)
        else:
            rows[name] = row
    by_arm = {
        arm: aggregate([v for k, v in rows.items() if k.endswith("/" + arm)]) for arm in study.ARMS
    }
    totals = dict(
        orders=len(JOBS),
        projects=len(first["inputs"]["sources"]),
        drafts=len(start),
        initial=dict(Counter(start.values())),
        attempts=len(rows),
        protocol_controls=len(controls),
        rejected_controls=sum(v["safe"] for v in controls.values()),
        unique_grades=[len(frame["grades"]) for frame in (first, second)],
        identical=canonical(first) == canonical(second),
        equivalent=all(v["equivalent"] for v in [*rows.values(), *controls.values()]),
        strict_drafts=sum(
            all(rows[k + "/" + arm]["identical"] for arm in study.ARMS) for k in start
        ),
        disputed=[k for k, v in rows.items() if v["status"] == "disputed"],
        peak_frame=max(v.get("peak_frame", 0) for v in [*rows.values(), *controls.values()]),
        arms=by_arm,
        model_calls=0,
        holdouts=0,
        approved=0,
    )
    return dict(totals=totals, rows=rows, controls=controls)


def load(folder):
    files = {
        name: (folder / name).read_bytes()
        for name in ("protocol.json", "measurements.json", "repeat.json", "summary.json")
    }
    lock = (folder / "results.lock").read_bytes()
    need(
        digest(lock) == RESULTS and canonical({k: digest(v) for k, v in files.items()}) == lock,
        "archive_lock",
    )
    report = compare(folder, parse(files["measurements.json"]), parse(files["repeat.json"]))
    need(canonical(report) == files["summary.json"], "audit_drift")
    return report
