"""Local archival verification plus a compact, shareable numerical record (no source assets)."""

import json
from collections import Counter
from hashlib import sha256
from xml.etree.ElementTree import ParseError

from ..functional import spice
from ..functional.calibration import ABSOLUTE_ERROR, TARGET, aggregate
from ..functional.grade import assess, write_json
from .artifact import preserved_digest, read_changes, recover
from .brief import PROJECT, PROTOCOL, TASKS
from .solver import predictions
from .validation import ARMS, plan


def _check(condition, label):
    if not condition:
        raise ValueError(label)


def raw(folder, case, protected):
    path = folder / "evidence"
    task = TASKS[case["task"]]
    if not (path / "grade.json").exists():
        return dict(status="missing")
    r = json.loads((path / "grade.json").read_bytes())
    _check(
        r["protocol"] == PROTOCOL and r["task"] == task.key and r["project_sha256"] == PROJECT,
        "source",
    )
    if r["status"] == "runtime_error":
        return dict(status="runtime_error", reason=r["reason"])
    if r["status"] not in ("pass", "electrical_failure"):
        raise ValueError("unmeasured_submission")
    _check(r["engines"] == TARGET, "versions")
    choices, digest = read_changes(task, folder / "changes.json")
    _check(choices == case["choices"] and r["submitted_sha256"] == digest, "submission")
    files = {}
    for p in path.rglob("*"):
        _check(not p.is_symlink(), "linked_artifact")
        if p.is_file() and p != path / "grade.json":
            files[p.relative_to(path).as_posix()] = sha256(p.read_bytes()).hexdigest()
    _check(r["artifacts"] == files, "hashes")
    project = path / "project"
    board = project / "StickHub.kicad_pcb"
    _check(r["saved_sha256"] == sha256(board.read_bytes()).hexdigest(), "board")
    _check(
        protected == r["protected_before"] == r["protected_after"] == preserved_digest(task, board),
        "preservation",
    )
    erc = json.loads((project / "scan.erc.json").read_bytes())
    drc = json.loads((project / "scan.drc.json").read_bytes())
    _check(erc["sheets"] and not any(s["violations"] for s in erc["sheets"]), "erc")
    _check(not (drc["violations"] or drc["unconnected_items"] or drc["schematic_parity"]), "drc")
    devices = recover(task, board, project / "scan.xml", choices)
    _check({k: list(v) for k, v in devices.items()} == r["devices"], "devices")
    deck, probes = spice.deck(task, devices)
    _check((path / "test.cir").read_bytes() == deck.encode(), "deck")
    values = spice.measurements((path / "simulation.log").read_text(encoding="utf8"), probes)
    for key, value in assess(task, values).items():
        _check(value == r[key], "grade")
    return dict(status="measured", values=[v for *_, v in values], warnings={})


def summarize(rows, study):
    cases = study["cases"]
    _check([r["id"] for r in rows] == [c["id"] for c in cases], "Incorrect design sequence")
    tasks = {}
    counts = Counter()
    for key, task in TASKS.items():
        subset = [case for case in cases if case["task"] == key]
        chosen = [case["choices"] for case in subset]
        evidence = [r for r in rows if r["id"].startswith(key + "-")]
        result = aggregate(task, evidence, choices=chosen, model=predictions)
        controls = {}
        for case, row in zip(subset, evidence, strict=True):
            for arm in case["reasons"]:
                if arm in ARMS:
                    controls[arm] = dict(
                        id=case["id"],
                        choices=case["choices"],
                        passed=case["id"] in result["passing"]
                        if row["status"] == "measured"
                        else None,
                    )
        tasks[key] = dict(controls=controls, **result)
        counts.update(result["counts"])
    return dict(
        protocol=PROTOCOL,
        project_sha256=PROJECT,
        engines=TARGET,
        evidence="local recorded native checks with analytical reference, sampled designs",
        independent_projects=1,
        population=study["population"],
        limits=ABSOLUTE_ERROR,
        counts=dict(counts),
        tasks=tasks,
        accepted=all(not t["exceptions"] for t in tasks.values()),
    )


def audit(archive, out):
    spec = plan()
    record = json.loads((archive / "plan.json").read_bytes())
    protected = record["protected"]
    _check(record == dict(**spec, engines=TARGET, protected=protected), "Cohort plan changed")
    if out.resolve().is_relative_to(archive.resolve()):
        raise ValueError("Choose a new directory outside the native results")
    rows = []
    for case in spec["cases"]:
        try:
            row = raw(archive / "cases" / case["id"], case, protected)
        except (
            OSError,
            ValueError,
            KeyError,
            IndexError,
            TypeError,
            ParseError,
            spice.SimulatorError,
        ) as exc:
            detail = (
                str(exc)
                if type(exc) is ValueError and str(exc).isidentifier()
                else type(exc).__name__
            )
            row = dict(status="archive_error", reason=detail)
        rows.append(dict(id=case["id"], **row))
    result = summarize(rows, spec)
    out.mkdir(parents=True, exist_ok=False)
    data = b"".join(
        (json.dumps(row, allow_nan=False, separators=(",", ":")) + "\n").encode() for row in rows
    )
    (out / "measurements.jsonl").write_bytes(data)
    result["measurements_sha256"] = sha256(data).hexdigest()
    write_json(out / "summary.json", result)
    return result


def check(archive):
    data = (archive / "measurements.jsonl").read_bytes()
    result = summarize([json.loads(line) for line in data.splitlines()], plan())
    result["measurements_sha256"] = sha256(data).hexdigest()
    _check(json.loads((archive / "summary.json").read_bytes()) == result, "Unexpected summary")
    return result
