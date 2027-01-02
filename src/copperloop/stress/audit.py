"""Reconcile routed designs, compact measurement records and fine-step diagnostics."""

import json
from collections import Counter
from hashlib import sha256
from xml.etree.ElementTree import ParseError

from ..design import audit, bench, network
from ..design.audit import require
from ..functional.calibration import ABSOLUTE_ERROR, TARGET
from ..functional.grade import write_json
from . import study, window
from .brief import STRESS
from .enumeration import gate


def _task(row):
    d = row["design"]
    return network.electrical(STRESS, d["netlist"], d["bom"])


def _raw(folder, row):
    record = audit._raw(folder, row, brief=STRESS)
    if "issue" in record:
        return record
    if (folder / "diagnostic_error.json").exists():
        return dict(issue="runtime_error", reason="diagnostic_error")
    diagnostic = folder / "diagnostic"
    if diagnostic.exists():
        text, labels = window.deck(_task(row))
        require((diagnostic / "window.cir").read_text(encoding="ascii") == text, "window_deck")
        record["window"] = window.parse(
            (diagnostic / "window.log").read_text(encoding="utf8"), labels
        )
    return record


def _score(row, record):
    r = audit._score(row, record, brief=STRESS)
    expected = row["arm"] in study.WITNESSES
    accepted = r["passed"] is expected and not r.get("disagreements")
    if r["passed"] is None:
        return dict(**r, accepted=False)
    task = _task(row)
    worst = {}
    minima = {}
    if record["values"]:
        _, probes = bench.deck(task)
        for (scene, label, check), value in zip(probes.values(), record["values"], strict=True):
            margin = min(value - check.low, check.high - value) / (check.high - check.low)
            key = gate(scene, check)
            if key not in worst or margin < worst[key]["margin"]:
                worst[key] = dict(
                    margin=round(margin, 9),
                    scene=scene,
                    corner=label,
                    signal=check.signal,
                    us=check.us,
                    value=value,
                    low=check.low,
                    high=check.high,
                )
            if scene == "combined":
                minima[label] = min(minima.get(label, value), value)
    require(r["passed"] == ("window" in record), "sweep_missing")
    diagnostic = None
    if r["passed"]:
        samples = window.audit(task, record["window"], minima)
        diagnostic = dict(
            corners=len(samples),
            worst=min(samples, key=lambda v: v["measured"]),
            max_gap=max(v["gap"] for v in samples),
            max_error=max(v["error"] for v in samples),
            below_limit=sum(v["measured"] < 4.75 for v in samples),
        )
        # Fail the audit on a diagnostic inconsistency without changing the design grade.
        accepted &= diagnostic["max_error"] <= ABSOLUTE_ERROR["vout"]
    if row["arm"] == "blank":
        accepted &= r["status"] == "physical_failure"
    elif not expected:
        accepted &= r["status"] == "electrical_failure"
    if row["arm"].startswith("prior_"):
        accepted &= worst["prior"]["margin"] >= 0 and worst["early"]["margin"] < 0
    return dict(**r, accepted=accepted, worst=worst, diagnostic=diagnostic)


def summarize(plan, records):
    results = []
    for row, record in zip(plan["trials"], records, strict=True):
        require(row["arm"] == record["arm"], "order")
        results.append(_score(row, record["evidence"]))
    graphs = {r["graph"] for r in results if r["passed"]}
    return dict(
        protocol=study.PROTOCOL,
        engines=TARGET,
        plan_sha256=sha256(json.dumps(plan, sort_keys=True).encode()).hexdigest(),
        accepted=len(graphs) >= 2 and all(r["accepted"] for r in results),
        briefs=1,
        models=0,
        counts=dict(Counter(r["status"] for r in results)),
        probes=sum(r.get("probes", 0) for r in results),
        disagreements=sum(len(r.get("disagreements", [])) for r in results),
        results=results,
    )


def verify(archive, out):
    require(not out.resolve().is_relative_to(archive.resolve()), "Keep the control archive intact")
    plan = study.plan()
    require(
        json.loads((archive / "plan.json").read_bytes()) == dict(**plan, engines=TARGET), "plan"
    )
    records = []
    for row in plan["trials"]:
        try:
            raw = _raw(archive / STRESS.key / row["arm"], row)
        except (
            OSError,
            ValueError,
            RuntimeError,
            KeyError,
            IndexError,
            TypeError,
            ParseError,
        ) as exc:
            reason = (
                str(exc)
                if type(exc) is ValueError and str(exc).isidentifier()
                else type(exc).__name__
            )
            raw = dict(issue="archive_error", reason=reason)
        records.append(dict(arm=row["arm"], evidence=raw))
    result = summarize(plan, records)
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "measurements.json", records)
    result["measurements_sha256"] = sha256((out / "measurements.json").read_bytes()).hexdigest()
    write_json(out / "summary.json", result)
    return result


def check(archive):
    raw = (archive / "measurements.json").read_bytes()
    try:
        result = summarize(study.plan(), json.loads(raw))
    except (KeyError, IndexError, AttributeError, TypeError, OverflowError) as exc:
        raise ValueError("Invalid stress archive") from exc
    result["measurements_sha256"] = sha256(raw).hexdigest()
    require(result == json.loads((archive / "summary.json").read_bytes()), "summary")
    return result
