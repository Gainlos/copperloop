"""Recompute the passive audit from raw native logs, without calling KiCad or ngspice."""

import json
import math
from collections import Counter
from hashlib import sha256
from pathlib import Path

from ..real.dataset import error_counts
from . import spice
from .analysis import enumerate_options, predict
from .census import identities, manifest
from .fixture import extract
from .grade import assess, write_json
from .spec import PROTOCOL, TASKS

ABSOLUTE_ERROR = {"vout": 0.0005, "isupply": 0.0000005}
TARGET = {"kicad": "10.0.8", "ngspice": "44.2"}
AUDIT = "copperloop-passive-calibration-2"
LEGACY_AUDIT = "copperloop-passive-calibration-1"
LEGACY = "copperloop-passive-1"
LEGACY_CODE = {
    "spec.py": "90decda795143fe512cde9eccb38cb0c8f07ede86673f333577732365b2f71f5",
    "fixture.py": "5bb886bee3f9f40b0b53296df0293c53adcf2786428274a352ef5ec8bbe16b83",
    "spice.py": "7a1ac45de9dbdd684d1fb10e381f22f25895261565596546b5877abf48d9c619",
    "grade.py": "7b526fd30d3f127b3b84c97df883c92aeab1d5f736e8f6d1e00060802ff56598",
    "analysis.py": "454d5991675e77ad1db51346bc42094dcda27a2edf234d8cb4c4672e6251cf61",
    "census.py": "8fd45433a9fdcf3d03d8d39f53dbc3daf1c94952c415cecd0e5369249b961063",
}


def _require(condition, reason):
    if not condition:
        raise ValueError(reason)


def _native(folder, case, *, protocol=PROTOCOL):
    """Recheck a local record. DRC is recorded evidence. This does not rerun KiCad."""
    path = folder / "grade.json"
    if not path.exists():
        return dict(status="missing")
    report = json.loads(path.read_bytes())
    task = TASKS[case["task"]]
    _require(report["task"] == task.key and report["protocol"] == protocol, "task")
    _require(
        report["submitted_sha256"] == case["sha256"] and report["engines"] == TARGET, "identity"
    )
    files = {
        p.name: sha256(p.read_bytes()).hexdigest()
        for p in folder.iterdir()
        if p != path and p.is_file() and not p.is_symlink()
    }
    _require(files == report["artifacts"], "artifact_digest")
    if report["status"] == "runtime_error":
        return dict(status="runtime_error", reason=report["reason"])
    _require(
        {"simulation.log", "submission.kicad_pcb", "submission.drc.json", "test.cir"}
        <= files.keys(),
        "artifacts",
    )
    native = json.loads((folder / "submission.drc.json").read_bytes())
    _require(
        error_counts(native) == (0, 0) and not any(v.get("excluded") for v in native["violations"]),
        "drc",
    )
    warnings = dict(Counter(v["type"] for v in native["violations"] if v["severity"] == "warning"))
    _require(report["drc"] == dict(errors=0, opens=0, excluded=0, warnings=warnings), "drc_summary")
    devices = extract(task, folder / "submission.kicad_pcb", case["choices"])
    _require(report["devices"] == {k: list(v) for k, v in devices.items()}, "devices")
    deck, probes = spice.deck(task, devices, legacy=protocol == LEGACY)
    _require(deck.encode() == (folder / "test.cir").read_bytes(), "deck")
    measured = spice.measurements((folder / "simulation.log").read_text(encoding="utf8"), probes)
    for key, value in assess(task, measured).items():
        _require(report[key] == value, "grade_mismatch")
    return dict(status="measured", values=[v for *_, v in measured], warnings=warnings)


def _read_native(archive, cases, protocol):
    plan = json.loads((archive / "plan.json").read_bytes())
    _require(
        protocol in (PROTOCOL, LEGACY)
        and plan
        == dict(
            protocol=protocol,
            engines=TARGET,
            code=LEGACY_CODE if protocol == LEGACY else identities(),
            cases=cases,
        ),
        "Census plan or code digest mismatch",
    )
    for case in cases:
        try:
            record = _native(archive / "cases" / case["id"], case, protocol=protocol)
        except (OSError, ValueError, KeyError, TypeError, IndexError, spice.SimulatorError) as exc:
            reason = (
                str(exc)
                if type(exc) is ValueError or isinstance(exc, spice.SimulatorError)
                else type(exc).__name__
            )
            record = dict(status="archive_error", reason=reason[:100])
        yield dict(id=case["id"], **record)


def aggregate(task, rows, *, choices=None, model=predict):
    """Check recorded probes against a separate analytical model for the exact cohort."""
    opts = enumerate_options(task) if choices is None else choices
    predictions = dict(model(task, opts))
    # Order is part of the compact evidence format.
    order = [
        (scene.key, corner, c)
        for scene in task.scenarios
        for corner in _labels(task)
        for c in scene.checks
    ]
    _require(
        len(order) == len(predictions) and set(order) == predictions.keys(),
        "Probe coverage mismatch",
    )
    stats = Counter()
    maxima = {}
    exceptions = []
    nominal_only = []
    passing = []
    for i, (row, choices) in enumerate(zip(rows, opts, strict=True)):
        stats["expected"] += 1
        if row["status"] != "measured":
            _require(
                row["status"] in ("runtime_error", "archive_error", "missing"), "Unknown status"
            )
            stats[row["status"]] += 1
            exceptions.append(row)
            continue
        stats["measured"] += 1
        stats["warnings"] += sum(row["warnings"].values())
        actual_ok = predicted_ok = nominal = True
        failures = []
        for key, observed in zip(order, row["values"], strict=True):
            name, corner, check = key
            _require(type(observed) in (int, float) and math.isfinite(observed), "Bad measurement")
            predicted = float(predictions[key][i])
            passed = check.low <= observed <= check.high
            expected = check.low <= predicted <= check.high
            actual_ok &= passed
            predicted_ok &= expected
            if corner == "nominal":
                nominal &= passed
            err = abs(predicted - observed)
            point = dict(
                id=row["id"],
                scenario=name,
                corner=corner,
                signal=check.signal,
                us=check.us,
                actual=observed,
                predicted=predicted,
                low=check.low,
                high=check.high,
                error=err,
            )
            if err > maxima.get(check.signal, {}).get("error", -1):
                maxima[check.signal] = point
            stats["probes"] += 1
            outside = err > ABSOLUTE_ERROR[check.signal]
            stats["error_limit_exceeded"] += int(outside)
            stats["probe_disagreements"] += int(passed != expected)
            if outside or passed != expected:
                failures.append(point)
        stats["nominal_passes"] += int(nominal)
        stats["passes"] += int(actual_ok)
        stats["verdict_disagreements"] += int(actual_ok != predicted_ok)
        if failures:
            exceptions.append(dict(id=row["id"], choices=choices, probes=failures))
        if nominal and not actual_ok:
            nominal_only.append(row["id"])
        if actual_ok:
            passing.append(row["id"])
    return dict(
        counts={
            key: stats[key]
            for key in (
                "expected",
                "measured",
                "missing",
                "runtime_error",
                "archive_error",
                "warnings",
                "probes",
                "nominal_passes",
                "passes",
                "error_limit_exceeded",
                "probe_disagreements",
                "verdict_disagreements",
            )
        },
        passing=passing,
        nominal_only=nominal_only,
        worst_points=maxima,
        exceptions=exceptions,
    )


def _labels(task):
    from .spec import corners

    return [label for label, _ in corners(task)]


def summarize(rows, cases, *, protocol=AUDIT):
    _require(protocol in (AUDIT, LEGACY_AUDIT), "Unknown calibration format")
    _require(
        [r["id"] for r in rows] == [c["id"] for c in cases], "Missing, extra or reordered designs"
    )
    tasks = {
        key: aggregate(task, [r for r in rows if r["id"].startswith(key + "-")])
        for key, task in TASKS.items()
    }
    counts = Counter()
    for item in tasks.values():
        counts.update(item["counts"])
    return dict(
        protocol=protocol,
        evidence="recorded native measurements compared with analytical predictions",
        design_units="public catalogue combinations",
        limits=ABSOLUTE_ERROR,
        engines=TARGET,
        counts=dict(counts),
        accepted=all(not t["exceptions"] for t in tasks.values()),
        tasks=tasks,
    )


def audit(archive: Path, out: Path):
    cases = manifest()
    if out.resolve().is_relative_to(archive.resolve()):
        raise ValueError("Keep the audit outside the native run")
    protocol = json.loads((archive / "plan.json").read_bytes())["protocol"]
    rows = list(_read_native(archive, cases, protocol))
    out.mkdir(parents=True, exist_ok=False)
    data = b"".join(
        (json.dumps(r, separators=(",", ":"), allow_nan=False) + "\n").encode() for r in rows
    )
    (out / "measurements.jsonl").write_bytes(data)
    report = summarize(rows, cases, protocol=LEGACY_AUDIT if protocol == LEGACY else AUDIT)
    report["measurements_sha256"] = sha256(data).hexdigest()
    write_json(out / "summary.json", report)
    return report


def check(archive: Path):
    data = (archive / "measurements.jsonl").read_bytes()
    rows = [json.loads(line) for line in data.splitlines()]
    result = summarize(
        rows,
        manifest(),
        protocol=json.loads((archive / "summary.json").read_bytes()).get("protocol"),
    )
    result["measurements_sha256"] = sha256(data).hexdigest()
    _require(
        json.loads((archive / "summary.json").read_bytes()) == result, "Calibration summary changed"
    )
    return result
