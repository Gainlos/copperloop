"""Reconcile only complete post-join evidence. Never vote away a disagreement."""

from collections import Counter

from ..blind.workorder import canonical, digest, parse
from ..intake import cohort, screen
from ..transferlab import archive as prior
from ..transferlab import electrical, native, spice
from ..transferlab.contract import JOBS, need, parts
from . import study

POLICY = "1c6a9528859c8e981a2df3b041b94017ba5f19b35410f02fa36f1d72972b4219"
TARGET = {"uuid": "electrical", "order": "population", "split": "legacy"}
CONTROLS = {
    "uuid": "fixture_endpoints",
    "order": "bill_content",
    "split": "legacy_component_changed",
}


def pinned(folder):
    need(study.lock(folder) == POLICY, "reader_policy_lock")
    return POLICY


def same(left, right, code):
    need(canonical(left) == canonical(right), code)


def outcome(state, reason=None):
    return dict(decision=state, reasons=[reason] if reason else [])


def independent(record):
    if "checks" not in record:
        need(record["status"] == "unresolved" and record["issue"], "static_unavailable")
        return outcome("unresolved", record["issue"])
    checks = record["checks"]
    need(checks and all(type(v) is bool or v is None for v in checks.values()), "static_checks")
    state = (
        "fail"
        if False in checks.values()
        else ("unresolved" if None in checks.values() else "pass")
    )
    need(
        record["passed"] is {"pass": True, "fail": False, "unresolved": None}[state]
        and record["status"] == state,
        "static_verdict",
    )
    if state == "pass":
        need(
            not record["issues"]
            and set(checks)
            == {
                "documents",
                "rules",
                "old_components_and_networks",
                "anchors",
                "existing_copper",
                "bill",
                "extensions",
                "placement",
                "connections",
                "schematic",
                "nominal",
                "endpoints",
            }
            and all(min(record[k].values()) > 1e-7 for k in ("nominal", "endpoints")),
            "static_margins",
        )
    else:
        need(record["issues"], "missing_reason")
    return dict(decision=state, reasons=record["issues"])


def physical(job, record, baseline):
    state = record["status"]
    if "scope" not in record:
        need(state == "unresolved" and record["issue"], "native_unavailable")
        return outcome("unresolved", record["issue"])
    scope = record["scope"]
    need(
        set(scope["checks"])
        == {"files", "immutable", "library_tables", "libraries", "schematic", "pcb"}
        and all(type(v) is bool for v in scope["checks"].values())
        and scope["passed"] is all(scope["checks"].values()),
        "scope",
    )
    if "after" not in record:
        need(not scope["passed"] and state in ("unresolved", "scope_failure"), "premature")
        return outcome("unresolved", "scope")
    before, after = record["before"], record["after"]
    same(before, baseline, "source_evidence")
    need(
        cohort.sha(after["saved"])
        and cohort.sha(after["diagnostics"])
        and after["saved"] != before["saved"]
        and sum(after["types"].values())
        == sum(sum(v.values()) for v in after["violations"].values()),
        "saved_evidence",
    )
    preservation = record["preservation"]
    need(
        preservation["passed"] is all(preservation["checks"].values())
        and bool(preservation["checks"]),
        "preservation",
    )
    checks = record["checks"]
    for k, v in dict(
        native=not screen.blockers(after),
        diagnostics=after["diagnostics"] == before["diagnostics"],
        legacy=not record["changed"],
        scope=scope["passed"],
        preserved=preservation["passed"],
    ).items():
        need(checks[k] is v, "engineering_gates")
    if state == "unresolved":
        need(record.get("issue") or "analysis" in record, "unresolved")
        if "analysis" not in record:
            return outcome("unresolved", record["issue"])
    need(
        set(checks)
        == {
            "scope",
            "native",
            "diagnostics",
            "preserved",
            "legacy",
            "inventory",
            "netlist",
            "population",
            "mounts",
            "copper",
        }
        and all(type(v) is bool for v in checks.values()),
        "complete_readback",
    )
    channels = record["channels"]
    need(
        len(channels) == len(JOBS[job])
        and 0 < record["geometry"]["lead_mm"] <= 40 * len(channels)
        and 0 <= record["geometry"]["vias"] <= len(channels)
        and record["geometry"]["pieces"] >= 4 * len(channels),
        "physical_limits",
    )
    expected = {
        row["ref"]: dict(
            value=row["value"],
            footprint=row["footprint"],
            quantity="1",
            populate="no" if row["ref"].startswith("TP") else "yes",
        )
        for row in parts(JOBS[job], channels)
    }
    same(expected, record["expected_order"], "order_from_readback")
    if not all(checks.values()):
        need(
            state == "physical_failure" and "analysis" not in record and "spice" not in record,
            "physical_before_electrical",
        )
        return dict(decision="fail", reasons=sorted(k for k, v in checks.items() if not v))
    analytical = record["analysis"]
    simulation = record["spice"]
    need(
        analytical["kind"] == job.split("-")[1]
        and analytical["channels"] == channels
        and electrical.audit(analytical)
        and spice.audit(electrical.spice_cases(analytical), simulation)
        and state == native.verdict(analytical, simulation),
        "electrical_check",
    )
    if state == "unresolved":
        return outcome(state, "simulation")
    return outcome("pass") if state == "pass" else outcome("fail", "electrical")


def inspect(folder, data):
    need(set(data) == {"inputs", "records", "key"}, "audit_keys")
    meta = data["inputs"]
    members = data["key"]
    previous = parse((folder.parent / "v47/measurements.json").read_bytes())
    need(
        set(members) == {job + "/" + variant for job in JOBS for variant in study.KINDS}
        and all(cohort.sha(x) for x in members.values())
        and len(set(members.values())) == len(members)
        and cohort.sha(meta["nonce"]),
        "roster",
    )
    order = study.dispatch(meta["nonce"], members)
    same(
        meta,
        dict(
            policy=pinned(folder),
            image=previous["image"],
            source=previous["sources"],
            nonce=meta["nonce"],
            order=order,
            manifest=digest(canonical(members)),
        ),
        "assignment",
    )
    mapping = {v: k for k, v in members.items()}
    tasks = [
        (mapping[identity], identity, reader) for identity in order for reader in study.READERS
    ]
    readings = data["records"]
    need(len(readings) == len(tasks), "missing_records")
    result = {k: {} for k in members}
    for row, (name, identity, reader) in zip(readings, tasks, strict=True):
        job = name.split("/")[0]
        need(
            set(row) == {"submitted", "job", "reader", "observed"}
            and row["submitted"] == identity
            and row["job"] == job
            and row["reader"] == reader,
            "unbound_record",
        )
        value = row["observed"]
        if reader == "reader":
            reading = independent(value)
        else:
            baseline = previous["cases"][job + "/participant"]["physical"]["before"]
            reading = physical(job, value, baseline)
        result[name][reader] = dict(reading, evidence=digest(canonical(value)))
    return result


def classify(name, reader, reading):
    variant = name.split("/")[1]
    tag, kind = variant.split("_")
    positive = kind == "ok"
    decision = reading["decision"]
    reason = (TARGET if reader == "native" else CONTROLS)[tag]
    if decision == "unresolved":
        return "unresolved"
    if decision == "pass":
        return "correct_accept" if positive else "false_accept"
    if positive:
        return "false_reject"
    return "correct_reject" if reason in reading["reasons"] else "wrong_reason"


def compare(folder, a, b):
    prior.load(folder.parent / "v47")
    same(a["key"], b["key"], "case_drift")
    need(
        a["inputs"]["nonce"] != b["inputs"]["nonce"]
        and a["inputs"]["order"] != b["inputs"]["order"],
        "repeat_dispatch",
    )
    left, right = inspect(folder, a), inspect(folder, b)
    rows = {}
    for name in sorted(left):
        stable = canonical(left[name]) == canonical(right[name])
        results = {
            k: classify(name, k, v) if v == right[name][k] else "disputed"
            for k, v in left[name].items()
        }
        decisions = {v["decision"] for v in left[name].values()}
        agree = stable and len(decisions) == 1 and "unresolved" not in decisions
        rows[name] = dict(
            readings=left[name],
            repeat=None if stable else right[name],
            stable=stable,
            agree=agree,
            results=results,
            confirmed=agree and all(s.startswith("correct_") for s in results.values()),
        )
    totals = dict(
        cases=len(rows),
        equivalents=len(rows) // 2,
        defects=len(rows) // 2,
        orders=len(JOBS),
        projects=len(a["inputs"]["source"]),
        stable=sum(x["stable"] for x in rows.values()),
        agreed=sum(x["agree"] for x in rows.values()),
        confirmed=sum(x["confirmed"] for x in rows.values()),
        calibrated=all(x["confirmed"] for x in rows.values()),
        by_reader={
            r: dict(Counter(item["results"][r] for item in rows.values())) for r in study.READERS
        },
        pending=[name for name, item in rows.items() if not item["confirmed"]],
        holdouts=0,
        model_calls=0,
    )
    return dict(totals=totals, rows=rows)


RESULTS = "a0ce308aee4269057afcf9e2dec22be73286de19d3c50d106b2f27c3898bd277"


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
    same(report, parse(files["summary.json"]), "summary_drift")
    return report
