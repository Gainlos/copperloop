"""Recheck the exact additive delta, saved terminals and nonlinear LED behavior."""

import json
from collections import Counter
from hashlib import sha256
from xml.etree.ElementTree import ParseError

from ..design.audit import require
from ..design.grade import hashes
from ..functional import spice
from ..functional.calibration import TARGET
from ..functional.grade import write_json
from . import electrical, grade, layout, patch, physical, study
from .spec import ORDERS, PROTOCOL


def _intake(folder, order, data, original, snapshot):
    evidence = folder / "evidence"
    if not (evidence / "grade.json").is_file():
        return dict(issue="missing")
    saved = json.loads((evidence / "grade.json").read_bytes())
    require(
        saved["protocol"] == PROTOCOL
        and saved["task"] == order.key
        and saved["project_sha256"] == order.project.source["digest"],
        "identity",
    )
    if saved["status"] == "runtime_error":
        return dict(issue="runtime_error", reason=saved.get("reason"))
    require(saved["artifacts"] == hashes(evidence), "files")
    submitted, digest = patch.read(folder / "patch.json")
    require(
        saved["submitted_sha256"] == digest and data == submitted and saved["engines"] == TARGET,
        "submission",
    )
    board = evidence / "project" / order.project.source["source"]["board"].split("/", 1)[1]
    actual = physical.inspect(order, board, original, snapshot, data)
    behavior = None
    values = []
    if all(actual["gates"].values()):
        device = actual["devices"]
        deck, probes = electrical.deck(order, **device)
        require((evidence / "branch.cir").read_text(encoding="ascii") == deck, "model")
        values = [
            v
            for *_, v in spice.measurements(
                (evidence / "branch.log").read_text(encoding="utf8"), probes
            )
        ]
        behavior = electrical.interpret(order, **device, observations=values)
    else:
        require(
            not (evidence / "branch.log").exists() and not (evidence / "branch.cir").exists(),
            "unexpected_simulation",
        )
    rebuilt = grade.result(actual, behavior)
    require(all(saved[key] == value for key, value in rebuilt.items()), "regrade")
    return dict(patch=data, physical=actual, values=values)


def score(order, arm, record):
    if "issue" in record:
        require(record["issue"] in ("runtime_error", "archive_error", "missing"), "issue")
        return dict(status=record["issue"], passed=None, reason=record.get("reason"))
    native = record["physical"]
    data = patch.validate(record["patch"])
    report = native["report"]
    gates = native["gates"]
    before, after = native["original"], native["readback"]
    require(gates["protected"] == physical.preserved(before, after), "preservation")
    require(gates["warnings"] == (before["warnings"] == after["warnings"]), "warnings")
    require(gates["added"] == bool(data), "feature")
    require(
        gates["native_clean"]
        == (
            not any(report[k] for k in ("errors", "opens", "parity"))
            and all(report[k] == order.project.source[k] for k in ("drc", "erc"))
        ),
        "warnings",
    )
    behavior = None
    if record["values"]:
        device = native["devices"]
        require(device == {k: data[k] for k in ("led", "resistor", "reverse")}, "device")
        behavior = electrical.interpret(order, **device, observations=record["values"])
    outcome = grade.result(native, behavior)
    row = dict(
        status=outcome["status"],
        passed=outcome["passed"],
        gates=gates,
        device=native["devices"],
        measurements=len(record["values"]),
        errors=report["errors"],
        opens=report["opens"],
        trace_mm=native["trace_mm"],
    )
    if behavior:
        nominal = all(
            p["low_a"] <= p["current_a"] <= p["high_a"] and p["power_w"] <= electrical.LIMIT
            for p in behavior["measurements"]
            if p["corner"] == "0"
        )
        row.update(
            gates=gates | behavior["gates"],
            nominal=nominal,
            unit_cents=behavior["unit_cents"],
            on_margin=behavior["on_margin"],
            agreement=behavior["agreement"],
            max_error_a=behavior["max_error_a"],
        )
    return row


def matches(arm, r):
    if r["passed"] is None or r.get("agreement") is False:
        return False
    if arm in ("joint", "alternate"):
        return r["passed"]
    if arm == "unchanged":
        return (
            r["status"] == "missing_feature"
            and r["gates"]["protected"]
            and r["gates"]["native_clean"]
        )
    if arm in ("open", "crossed"):
        return (
            r["status"] == "physical_failure"
            and not r["gates"]["native_clean"]
            and r["opens"] > 0
            and (r["errors"] > 0) == (arm == "crossed")
            and r["gates"]["protected"]
        )
    if arm == "one_k":
        return r["status"] == "electrical_failure" and not r["gates"]["on"]
    negative = {
        "supply": {"stock"},
        "margin": {"on"},
        "reverse": {"polarity", "on"},
        "short_current": {"short"},
    }
    return {k for k, v in r["gates"].items() if not v} == negative[arm] and (
        arm != "margin" or r.get("nominal")
    )


def summarize(records):
    results = []
    study_plan = study.plan()
    for row, record in zip(study_plan["trials"], records, strict=True):
        require(all(row[k] == record[k] for k in ("task", "arm")), "order")
        point = score(ORDERS[row["task"]], row["arm"], record["evidence"])
        results.append(dict(**row, **point, accepted=matches(row["arm"], point)))
    admission = {}
    for key in ORDERS:
        board = [t for t in results if t["task"] == key]
        placements = [
            r["evidence"].get("patch", {}).get("place")
            for r in records
            if r["task"] == key and r["arm"] in ("joint", "alternate")
        ]
        admission[key] = all(t["accepted"] for t in board) and placements[0] != placements[1]
    return dict(
        protocol=PROTOCOL,
        engines=TARGET,
        models=0,
        projects=study_plan["projects"],
        admission=admission,
        accepted=all(admission.values()),
        counts=dict(Counter(t["status"] for t in results)),
        passes={
            arm: sum(t["passed"] is True for t in results if t["arm"] == arm) for arm in study.ARMS
        },
        measurements=sum(t.get("measurements", 0) for t in results),
        disagreements=sum(t.get("agreement") is False for t in results),
        trials=results,
    )


def audit(archive, out):
    require(
        not out.resolve().is_relative_to(archive.resolve()), "Separate the audit and native outputs"
    )
    require(
        json.loads((archive / "plan.json").read_bytes()) == dict(**study.plan(), engines=TARGET),
        "plan",
    )
    records = []
    for order in ORDERS.values():
        project = archive / order.key
        data = None
        for arm in study.ARMS + study.FAULTS:
            try:
                if (project / "runtime.json").exists():
                    raw = dict(issue="runtime_error")
                elif not (project / arm / "evidence/grade.json").is_file():
                    raw = dict(issue="missing")
                else:
                    if data is None:
                        board = (
                            project
                            / "pristine"
                            / order.project.source["source"]["board"].split("/", 1)[1]
                        )
                        original = physical.baseline(order, board)
                        snap = layout.scene(board)
                        planned, stats = study.proposals(order, snap)
                        require(
                            json.loads((project / "search.json").read_bytes()) == stats, "search"
                        )
                        data = planned
                    raw = _intake(project / arm, order, data[arm], original, snap)
                    score(order, arm, raw)
            except (
                OSError,
                RuntimeError,
                ValueError,
                TypeError,
                KeyError,
                IndexError,
                AttributeError,
                ParseError,
            ) as exc:
                reason = (
                    str(exc)
                    if type(exc) is ValueError and str(exc).isidentifier()
                    else type(exc).__name__
                )
                raw = dict(issue="archive_error", reason=reason)
            records.append(dict(task=order.key, arm=arm, evidence=raw))
    result = summarize(records)
    out.mkdir(exist_ok=False, parents=True)
    write_json(out / "measurements.json", records)
    result["measurements_sha256"] = sha256((out / "measurements.json").read_bytes()).hexdigest()
    write_json(out / "summary.json", result)
    return result


def check(archive):
    data = (archive / "measurements.json").read_bytes()
    try:
        result = summarize(json.loads(data))
    except (KeyError, IndexError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("Invalid indicator archive") from exc
    result["measurements_sha256"] = sha256(data).hexdigest()
    require(result == json.loads((archive / "summary.json").read_bytes()), "summary")
    return result
