"""Compare actual exported engineering files. Keep approval, strict scope and native gates separate."""

import csv
from collections import Counter

from ..blind.workorder import canonical, digest, parse
from ..engineering import audit as score
from ..engineering import native as grader
from ..engineering import review
from ..functional.calibration import TARGET
from ..suite.pack import require
from . import drafts, native, session

ARCHIVE = (
    "protocol.json",
    "closure.json",
    "lock.json",
    "lock-v2.json",
    "AMENDMENT.md",
    "incident.json",
    "partial.json",
    "measurements.json",
    "summary.json",
)


def raw_files(task, packet):
    data = packet["data"]
    if "input" not in data:
        return None
    if task == "P01":
        return {"patch.json": data["input"].encode()}
    return {f: x.encode("ascii") for f, x in data["input"].items()}


def changed_cells(before, after):
    """Compare production fields by lot even when rows were reordered."""

    def read(data):
        lines = csv.reader(data.decode("ascii").splitlines(), strict=True)
        head = next(lines)
        return {(r[0], k): v for r in lines for k, v in zip(head, r, strict=True)}

    delta = []
    for name in sorted(before):
        a, b = read(before[name]), read(after[name])
        require(a.keys() == b.keys(), "lot_fields")
        delta.extend(
            f"{name}/{key}.{field}" for key, field in sorted(a) if a[key, field] != b[key, field]
        )
    return delta


def compare_files(task, before, after):
    if before is None or after is None:
        return None
    retained = drafts.retained(task, before, after)
    if task == "P01":
        a, b = (parse(x["patch.json"]) for x in (before, after))
        changed = [k for k in sorted(a.keys() | b.keys()) if a.get(k) != b.get(k)]
    else:
        changed = changed_cells(before, after)
    return dict(retained=retained, changed=changed, identical=before == after)


def measure_arm(label, trial, grades, files):
    start = trial["draft"]
    task = start.split("/")[0]
    action = trial["arms"].get(label)
    report = trial["diagnostic"]
    if action is None:
        decision = "original" if label == "original" else report["status"]
        proposed = None
        review_time = restore_time = None
    else:
        receipt = action["receipt"]
        decision = receipt["decision"]
        proposed = action["proposal"]
        review_time = receipt["review_seconds"]
        restore_time = receipt["restore_seconds"]
    selected = proposed if decision == "adopted" else start
    effect = compare_files(task, files[start], files[selected])
    if decision == "adopted" and label == "local" and effect:
        require(effect["retained"] and not effect["identical"], "lost_local_preference")
        if task == "K01":
            declared = {item["path"] for item in report["changes"]}
            actual = {field.split("/")[1] for field in effect["changed"]}
            require(
                actual == declared
                and len(effect["changed"]) == report["cost"]["changed_csv_cells"],
                "cell_mismatch",
            )
    passed = grades[selected]["passed"]
    return dict(
        decision=decision,
        proposal=proposed,
        selected=selected,
        passed=passed,
        status=grades[selected]["status"],
        failed=grades[selected]["failed"],
        effect=effect,
        strict_passed=None if effect is None or passed is None else passed and effect["retained"],
        review_seconds=review_time,
        restore_seconds=restore_time,
    )


def totals(rows, arm):
    grouped = [(row["arms"]["original"], row["arms"][arm]) for row in rows]
    pairs = [(a["passed"], b["passed"]) for a, b in grouped]
    repairs = sum(a is False and b is True for a, b in pairs)
    losses = sum(a is True and b is False for a, b in pairs)
    failed = sum(a is False for a, b in pairs)
    return dict(
        drafts=len(rows),
        first_failures=failed,
        passes=sum(b is True for _, b in pairs),
        strict_passes=sum(b["strict_passed"] is True for _, b in grouped),
        unresolved=sum(a is None or b is None for a, b in pairs),
        repairs=repairs,
        regressions=losses,
        decisions=dict(Counter(b["decision"] for _, b in grouped)),
        changed_preference=sum(
            b["effect"] is not None and not b["effect"]["retained"] for _, b in grouped
        ),
        recovered=sum(b["restore_seconds"] is not None for _, b in grouped),
        review_seconds=round(sum(b["review_seconds"] or 0 for _, b in grouped), 3),
        restore_seconds=round(sum(b["restore_seconds"] or 0 for _, b in grouped), 3),
    )


def adapter_locks(folder, closed):
    previous = (folder / "lock-v2.json").read_bytes()
    require(
        digest(previous) == "c83021586f2c5bac9fa73d776955b9527e7e920988e8e3c5a7ee4cc5d8e49e5e",
        "unexpected_measurement_lock",
    )
    old = parse(previous)
    current = native.contract(closed)
    require(
        old["closure"] == current["closure"] and old["protocol"] == current["protocol"],
        "changed_intervention",
    )
    require(
        old["engine"].keys() == current["engine"].keys()
        and [name for name in old["engine"] if old["engine"][name] != current["engine"][name]]
        == ["intervention/native.py"],
        "engine_scope",
    )
    actual = canonical(current)
    require((folder / "portable/lock.json").read_bytes() == actual, "native_implementation_changed")
    return digest(previous), digest(actual)


def calculate(folder, closed, readings):
    ids = native.validate(folder, closed)
    require(
        readings["lock"] in adapter_locks(folder, closed) and readings["engines"] == TARGET,
        "native_lock",
    )
    packets = readings["records"]
    require(set(packets) == ids, "missing_grades")
    grades = {}
    files = {}
    for key in sorted(ids):
        task, identity = key.split("/")
        grade = score.score(key, packets[key], {"input_sha256": identity})
        grades[key] = {k: grade[k] for k in ("status", "passed", "failed", "measurements")}
        blob = raw_files(task, packets[key])
        require(blob is None or review.fingerprint(blob) == identity, "input_drift")
        files[key] = blob
    rows = []
    for key in sorted(closed["trials"]):
        trial = closed["trials"][key]
        task, name = key.split("/")
        report = trial["diagnostic"]
        arms = {a: measure_arm(a, trial, grades, files) for a in session.ARMS}
        rows.append(
            dict(
                task=task,
                draft=name,
                stratum="stress" if name in drafts.EXTRA[task] else "legacy",
                issues=report["issues"],
                method=report["method"],
                reason=report["reason"],
                changes=report["changes"],
                cost=report["cost"],
                local_seconds=trial["local_seconds"],
                arms=arms,
            )
        )
    breakdown = {}
    for task in drafts.ROSTER:
        breakdown[task] = {}
        for group in ("legacy", "stress", "combined"):
            subset = [r for r in rows if r["task"] == task and group in ("combined", r["stratum"])]
            breakdown[task][group] = {a: totals(subset, a) for a in session.ARMS}
    return dict(
        amendment=incident(folder, closed, readings),
        unique_submissions=len(ids),
        grades=grades,
        rows=rows,
        by_task=breakdown,
        total={a: totals(rows, a) for a in session.ARMS},
        replacement_search_seconds=closed["inputs"]["replacement_search_seconds"],
        local_seconds=round(sum(r["local_seconds"] for r in rows), 3),
        local_checks=sum(r["cost"]["candidate_checks"] for r in rows),
        local_rejected=sum(r["reason"] == "candidate_recheck_failed" for r in rows),
        native_seconds=round(sum(v["native_seconds"] for v in packets.values()), 3),
    )


def replay_in_csv_order(evidence):
    # Canonical JSON sorts object keys. Recover the interrupted replay's
    # iteration order from the submitted, unmodified placement manifest.
    lines = csv.reader(evidence["input"]["placements.csv"].splitlines(), strict=True)
    next(lines)
    keys = [row[0] for row in lines]
    require(
        len(keys) == len(set(keys)) and set(keys) == evidence["record"].keys(), "unspecified_lots"
    )
    return grader.read_lots(evidence | dict(record={k: evidence["record"][k] for k in keys}))


def incident(folder, closed, readings):
    first = (folder / "lock.json").read_bytes()
    old = parse(first)
    revised = parse((folder / "lock-v2.json").read_bytes())
    require(
        old.keys() == revised.keys()
        and old["closure"] == revised["closure"]
        and old["protocol"] == revised["protocol"],
        "changed_participant",
    )
    require(
        old["engine"].keys() == revised["engine"].keys()
        and [key for key in old["engine"] if old["engine"][key] != revised["engine"][key]]
        == ["intervention/native.py"],
        "unrelated_amendment",
    )
    record = parse((folder / "incident.json").read_bytes())
    require(
        record["lock"] == digest(first) and record["closure"] == old["closure"], "incident_drift"
    )
    failed_key = "K01/" + record["submission"]
    require(failed_key == closed["trials"]["K01/both_lots"]["draft"], "incident_identity")
    replay = replay_in_csv_order(record["readback"])
    require(
        replay["failed"] == record["replay_order"]
        and record["original_order"] != replay["failed"]
        and record["different_fields"] == ["failed"],
        "incident_evidence",
    )
    native.compare_verdict(dict(replay, failed=record["original_order"]), replay)
    partial = parse((folder / "partial.json").read_bytes())
    require(
        len(partial) == 5
        and {k: digest(canonical(v)) for k, v in partial.items()} == record["completed"],
        "interrupted_records",
    )
    current = readings["records"]
    changed = [k for k, v in partial.items() if v["data"] != current["K01/" + k]["data"]]
    affected = record["readback"] == current[failed_key]["data"]
    return dict(
        prior_completed=len(partial),
        changed_payloads=changed,
        interrupted_payload_reproduced=affected,
    )


def load(folder):
    raw = {name: (folder / name).read_bytes() for name in ARCHIVE}
    require(
        (folder / "results.lock").read_bytes() == canonical({k: digest(v) for k, v in raw.items()}),
        "archive_drift",
    )
    closed = parse(raw["closure.json"])
    before, after = adapter_locks(folder, closed)
    first = parse(raw["measurements.json"])
    require(first["lock"] == before, "archived_lock")
    report = calculate(folder, closed, first)
    require(canonical(report) == raw["summary.json"], "changed_summary")
    proof = folder / "portable"
    rerun = (proof / "measurements.json").read_bytes()
    require(
        (proof / "results.lock").read_bytes()
        == canonical(dict(lock=after, measurements=digest(rerun))),
        "repeat_drift",
    )
    second = parse(rerun)
    require(second["lock"] == after, "replay_lock")
    portable = calculate(folder, closed, second)
    require(
        {k: v["data"] for k, v in first["records"].items()}
        == {k: v["data"] for k, v in second["records"].items()}
        and portable | {"native_seconds": report["native_seconds"]} == report,
        "changed_native_evidence",
    )
    return report
