"""Verify native front-end evidence and reproduce all controller ticks from the sampled inputs."""

import json
from collections import Counter
from functools import partial
from hashlib import sha256
from xml.etree.ElementTree import ParseError

import numpy as np

from ..design import audit as circuit
from ..design import network
from ..design.audit import require
from ..design.grade import hashes
from ..functional.calibration import TARGET
from ..functional.grade import write_json
from . import behavior, cpu, study, waveform
from .grade import DESIGN, PROGRAM
from .spec import BOARD, KEY, PROTOCOL, TRACES

VOLTAGE_ERROR = 5e-6


def _task(row):
    data = row["design"]
    return network.electrical(BOARD, data["netlist"], data["bom"])


def _replay(row, record, inputs):
    kind = row["controller"]
    try:
        program = cpu.decode(study.code(kind))
    except cpu.CodeError as exc:
        return dict(status="invalid_firmware", passed=False, reason=str(exc)), None
    hw = circuit._score(
        dict(task=BOARD.key, arm=row["board"], design=row["design"]), record["board_data"]
    )
    if hw["passed"] is None:
        raise ValueError("missing_board")
    if not hw["passed"]:
        return dict(status="hardware_failure", passed=False, board_status=hw["status"]), None
    require(not hw["disagreements"], "hardware_analytical")
    reference = partial(study.scalar, kind) if row["control"] else None
    try:
        response, events = behavior.execute(program, _task(row), inputs, reference=reference)
    except cpu.CodeError as exc:
        return dict(
            status="budget_exhausted" if str(exc) == "instruction_budget" else "invalid_firmware",
            passed=False,
            reason=str(exc),
        ), None
    return dict(
        status="pass" if response["passed"] else "behavior_failure",
        passed=response["passed"],
        behavior=response,
    ), events


def _intake(folder, row):
    out = folder / "evidence"
    if not (out / "grade.json").is_file():
        return dict(issue="missing"), None
    report = json.loads((out / "grade.json").read_bytes())
    require(report["protocol"] == PROTOCOL and report["task"] == KEY, "identity")
    require(hashes(out) == report["artifacts"], "artifacts")
    require(
        report["files_sha256"]
        == sha256(
            "".join(k + v for k, v in sorted(report["artifacts"].items())).encode()
        ).hexdigest(),
        "digest",
    )
    if report["status"] == "runtime_error":
        return dict(issue="runtime_error", reason=report.get("reason")), None
    source = folder / "input"
    raw = (source / PROGRAM).read_bytes()
    require(
        sha256(raw).hexdigest() == row["program_sha256"] and raw == study.code(row["controller"]),
        "firmware",
    )
    submitted = (source / DESIGN).read_bytes()
    require(json.loads(submitted) == row["design"], "design")
    record = {}
    if (out / "board").is_dir():
        require(
            report["program_sha256"] == row["program_sha256"]
            and report["words"] == len(cpu.decode(raw)),
            "code_identity",
        )
        native = circuit.audit_native(
            out / "board", submitted, dict(design=row["design"], task=BOARD.key)
        )
        record["board_data"] = native
        full = json.loads((out / "board/grade.json").read_bytes())
        require(
            all(full.get(k) == v for k, v in report["hardware"].items())
            and report["hardware"]["status"] == full["status"],
            "hardware",
        )
    waves = None
    if (out / "waves").is_dir():
        waves = {}
        for tr in TRACES:
            path = out / "waves" / tr.name
            text, signals = waveform.deck(_task(row), tr)
            require((path / "front.cir").read_text(encoding="ascii") == text, "pwl")
            waves[tr.name] = waveform.extract(path, signals)
    result, events = _replay(row, record, waves)
    if events is not None:
        require(events == json.loads((out / "events.json").read_bytes()), "event_trace")
    else:
        require(not (out / "events.json").exists(), "unexpected_trace")
    require(all(report[k] == v for k, v in result.items() if k != "board_status"), "response")
    return record, waves


def _compare(task, waves):
    targets = waveform.analytical(task)
    require(waves.keys() == targets.keys(), "trace_names")
    error = 0
    disagree = 0
    total = 0
    for key, values in waves.items():
        x = np.asarray(values, dtype=float)
        y = targets[key]
        require(x.shape == y.shape and np.isfinite(x).all(), "coverage")
        error = max(error, float(np.max(np.abs(x - y))))
        total += x.size
        disagree += sum(
            behavior.adc(a.item()) != behavior.adc(b.item())
            for a, b in zip(x.flat, y.flat, strict=True)
        )
    return dict(samples=total, max_voltage_error=round(error, 12), adc_disagreements=disagree)


def _expected(row):
    if row["board"] in ("blank", "link"):
        return "hardware_failure"
    return {
        "persistent": "pass",
        "loop": "budget_exhausted",
        "unsupported": "invalid_firmware",
    }.get(row["controller"], "behavior_failure")


def summarize(plan, records):
    frontends = {}
    results = []
    counts = Counter()
    for row, record in zip(plan["trials"], records["trials"], strict=True):
        hw, sw = row["board"], row["controller"]
        require((record["board"], record["controller"]) == (hw, sw), "order")
        if "issue" in record:
            require(
                record["issue"] in ("missing", "runtime_error", "archive_error"), "unknown_issue"
            )
            outcome = dict(status=record["issue"], reason=record.get("reason"), passed=None)
        else:
            waves = records["waves"].get(hw)
            if waves and hw not in frontends:
                frontends[hw] = _compare(_task(row), waves)
            outcome, _ = _replay(row, record, waves)
        counts[outcome["status"]] += 1
        results.append(
            dict(
                board=hw,
                controller=sw,
                control=row["control"],
                accepted=outcome["status"] == _expected(row),
                **outcome,
            )
        )
    valid = (
        all(t["accepted"] for t in results)
        and set(frontends) == set(study.HARDWARE)
        and all(
            r["max_voltage_error"] <= VOLTAGE_ERROR and not r["adc_disagreements"]
            for r in frontends.values()
        )
    )
    return dict(
        protocol=PROTOCOL,
        task=KEY,
        accepted=valid,
        models=0,
        engines=TARGET,
        counts=dict(counts),
        plan_sha256=sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest(),
        frontends=frontends,
        control_ticks=sum(r.get("behavior", {}).get("ticks", 0) for r in results if r["control"]),
        trials=results,
    )


def audit(archive, out):
    require(not out.resolve().is_relative_to(archive.resolve()), "Keep native grades separate")
    plan = study.plan()
    require(
        json.loads((archive / "plan.json").read_bytes()) == dict(**plan, engines=TARGET), "plan"
    )
    records = dict(waves={}, trials=[])
    for row in plan["trials"]:
        hw, sw = row["board"], row["controller"]
        try:
            item, waves = _intake(archive / hw / sw, row)
            if waves:
                require(records["waves"].setdefault(hw, waves) == waves, "nonrepeatable_input")
        except (
            OSError,
            ValueError,
            RuntimeError,
            KeyError,
            IndexError,
            TypeError,
            AttributeError,
            ParseError,
        ) as exc:
            reason = (
                str(exc)
                if type(exc) is ValueError and str(exc).isidentifier()
                else type(exc).__name__
            )
            item = dict(issue="archive_error", reason=reason)
        records["trials"].append(dict(board=hw, controller=sw, **item))
    result = summarize(plan, records)
    out.mkdir(parents=True, exist_ok=False)
    data = json.dumps(records, separators=(",", ":"), allow_nan=False).encode() + b"\n"
    (out / "samples.json").write_bytes(data)
    result["samples_sha256"] = sha256(data).hexdigest()
    write_json(out / "summary.json", result)
    return result


def check(archive):
    raw = (archive / "samples.json").read_bytes()
    try:
        result = summarize(study.plan(), json.loads(raw))
    except (KeyError, TypeError, AttributeError, IndexError, OverflowError) as exc:
        raise ValueError("Invalid sample archive") from exc
    result["samples_sha256"] = sha256(raw).hexdigest()
    require(result == json.loads((archive / "summary.json").read_bytes()), "summary")
    return result
