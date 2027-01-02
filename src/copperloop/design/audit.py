"""Rebuild native outcomes from recorded evidence, then compare independent RC predictions."""

import json
import math
from collections import Counter
from hashlib import sha256
from xml.etree.ElementTree import ParseError

from ..assembly.verify import SCH
from ..functional import grade, spice
from ..functional.calibration import ABSOLUTE_ERROR, TARGET
from ..functional.fixture import InvalidArtifact
from . import bench, controls, network, physical, render, solver
from .contract import PROTOCOL, TASKS, decode, mechanical, procurement
from .grade import hashes, result


def require(test, reason):
    if not test:
        raise ValueError(reason)


def _raw(folder, row, *, brief=None):
    path = folder / "evidence"
    if not (path / "grade.json").is_file():
        return dict(issue="missing")
    return audit_native(path, (folder / "design.json").read_bytes(), row, brief=brief)


def audit_native(path, submitted, row, *, brief=None, _legacy=False):
    require(json.loads(submitted) == row["design"], "design")
    saved = json.loads((path / "grade.json").read_bytes())
    require(saved["protocol"] == PROTOCOL and saved["task"] == row["task"], "identifiers")
    require(hashes(path) == saved["artifacts"], "evidence_hashes")
    if saved["status"] == "runtime_error":
        return dict(issue="runtime_error", reason=saved.get("reason"))
    try:
        data = decode(submitted)
    except InvalidArtifact as exc:
        require(
            saved["status"] == "invalid_artifact"
            and saved["passed"] is False
            and saved["reason"] == str(exc),
            "invalid",
        )
        return dict(invalid=str(exc))
    require(saved["submitted_sha256"] == sha256(submitted).hexdigest(), "input_hash")
    require(saved["engines"] == TARGET, "engines")
    brief = brief or TASKS[row["task"]]
    _, sch = render.compile_design(brief, data)
    require((path / SCH).read_bytes() == sch, "schematic")
    native, task = physical.inspect(brief, data, path, _legacy=_legacy)
    behavior = None
    values = []
    if all(v for k, v in physical.gates(native).items() if k != "procurement"):
        text, probes = bench.deck(task)
        require((path / "test.cir").read_text(encoding="ascii") == text, "deck")
        samples = spice.measurements((path / "simulation.log").read_text(encoding="utf8"), probes)
        values = [v for *_, v in samples]
        behavior = grade.assess(task, samples)
    else:
        require(
            not (path / "simulation.log").exists() and not (path / "test.cir").exists(),
            "unexpected_simulation",
        )
    regraded = result(data, native, behavior)
    require(all(saved[k] == v for k, v in regraded.items()), "grade")
    return dict(native=native, values=values)


def _score(row, record, *, brief=None):
    base = dict(task=row["task"], arm=row["arm"])
    if "issue" in record:
        require(record["issue"] in ("missing", "archive_error", "runtime_error"), "issue")
        return dict(**base, status=record["issue"], reason=record.get("reason"), passed=None)
    try:
        data = decode(json.dumps(row["design"]).encode())
    except InvalidArtifact as exc:
        require(record == {"invalid": str(exc)}, "invalid")
        return dict(**base, status="invalid_artifact", passed=False, reason=str(exc))
    native = record["native"]
    task = network.electrical(brief or TASKS[row["task"]], data["netlist"], data["bom"])
    require(
        native["graph"] == network.graph_key(task) and native["topology"] == network.problems(task),
        "graph",
    )
    require(native["purchase"] == procurement(data["bom"]), "cost")
    require(native["geometry"]["mechanical"] == mechanical(data["place"]), "mechanical")
    values = record["values"]
    behavior = None
    errors = {}
    disagreements = []
    if values:
        _, probes = bench.deck(task)
        samples = [(*p, v) for p, v in zip(probes.values(), values, strict=True)]
        behavior = grade.assess(task, samples)
        predicted = network.samples(task)
        for scene, label, check, v in samples:
            require(type(v) in (int, float) and math.isfinite(v), "value")
            estimate = predicted.pop((scene, label, check))
            delta = abs(v - estimate)
            errors[check.signal] = max(delta, errors.get(check.signal, 0))
            if delta > ABSOLUTE_ERROR[check.signal] or (check.low <= v <= check.high) != (
                check.low <= estimate <= check.high
            ):
                disagreements.append(
                    dict(
                        scene=scene,
                        corner=label,
                        signal=check.signal,
                        us=check.us,
                        estimate=estimate,
                        value=v,
                    )
                )
        require(not predicted, "unmeasured_points")
    r = result(data, native, behavior)
    return dict(
        **base,
        status=r["status"],
        passed=r["passed"],
        graph=native["graph"],
        gates=r["gates"],
        quality=r["quality"],
        probes=len(values),
        disagreements=disagreements,
        max_absolute_error=errors,
    )


def matches(t):
    if t["passed"] is None or t.get("disagreements"):
        return False
    if t["arm"] == "unknown":
        return t["status"] == "invalid_artifact" and t.get("reason") == "catalogue"
    gates = t.get("gates", {})
    if t["arm"] in ("open", "short"):
        return gates.get("drc") is False and gates.get("behavior") is None
    if t["arm"] == "collision":
        return gates.get("mechanical") is False and gates.get("behavior") is None
    if t["arm"] == "stock":
        return gates.get("procurement") is False and gates.get("behavior") is True
    if t["arm"] == "blank":
        return t["status"] == "physical_failure" and gates.get("behavior") is None
    if t["arm"] == "link" or (t["arm"] == "divider" and t["task"] != "D01"):
        return t["status"] == "electrical_failure" and gates.get("drc") is True
    return t["passed"] is True


def summarize(study, records):
    outcomes = []
    for row, record in zip(study["trials"], records, strict=True):
        require(record["task"] == row["task"] and record["arm"] == row["arm"], "order")
        t = _score(row, record["evidence"])
        outcomes.append(dict(t, accepted=matches(t)))
    admission = {}
    for task in TASKS:
        indexed = {t["arm"]: t for t in outcomes if t["task"] == task}
        admission[task] = (
            all(t["accepted"] for t in indexed.values())
            and indexed["joint"]["graph"] != indexed["alternate"]["graph"]
        )
    return dict(
        protocol=PROTOCOL,
        accepted=all(admission.values()),
        admission=admission,
        plan_sha256=sha256(json.dumps(study, sort_keys=True).encode()).hexdigest(),
        models=0,
        engines=TARGET,
        passes={
            arm: sum(t["passed"] is True for t in outcomes if t["arm"] == arm)
            for arm in solver.ARMS
        },
        counts=dict(Counter(t["status"] for t in outcomes)),
        probes=sum(t.get("probes", 0) for t in outcomes),
        disagreements=sum(len(t.get("disagreements", [])) for t in outcomes),
        trials=outcomes,
    )


def audit(archive, out):
    require(
        not out.resolve().is_relative_to(archive.resolve()), "Separate the archive and the audit"
    )
    study = controls.plan()
    require(
        json.loads((archive / "plan.json").read_bytes()) == dict(**study, engines=TARGET), "plan"
    )
    records = []
    for row in study["trials"]:
        try:
            evidence = _raw(archive / row["task"] / row["arm"], row)
            _score(row, evidence)
        except (
            OSError,
            ValueError,
            RuntimeError,
            IndexError,
            KeyError,
            TypeError,
            ParseError,
        ) as exc:
            reason = (
                str(exc)
                if type(exc) is ValueError and str(exc).isidentifier()
                else type(exc).__name__
            )
            evidence = dict(issue="archive_error", reason=reason)
        records.append(dict(task=row["task"], arm=row["arm"], evidence=evidence))
    result = summarize(study, records)
    out.mkdir(parents=True, exist_ok=False)
    grade.write_json(out / "measurements.json", records)
    result["measurements_sha256"] = sha256((out / "measurements.json").read_bytes()).hexdigest()
    grade.write_json(out / "summary.json", result)
    return result


def check(archive):
    raw = (archive / "measurements.json").read_bytes()
    try:
        result = summarize(controls.plan(), json.loads(raw))
    except (KeyError, IndexError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("Invalid control archive") from exc
    result["measurements_sha256"] = sha256(raw).hexdigest()
    require(result == json.loads((archive / "summary.json").read_bytes()), "summary")
    return result
