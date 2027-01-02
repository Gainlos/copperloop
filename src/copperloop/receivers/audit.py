"""Recompute each physical control and its point-by-point independent model comparison."""

import json
from collections import Counter
from hashlib import sha256
from xml.etree.ElementTree import ParseError

from ..functional import spice
from ..functional.calibration import ABSOLUTE_ERROR, TARGET
from ..functional.grade import assess, write_json
from ..sense.artifact import preserved_digest, read_changes
from .artifacts import extract, warning_signature
from .cohort import study
from .grade import gates
from .simulation import dc_deck
from .solver import ARMS, predicted
from .spec import BOARDS, PROTOCOL


def require(valid, message):
    if not valid:
        raise ValueError(message)


def _intake(folder, bench, case):
    """Offline re-audit of recorded native output. No participant files are executed."""
    evidence = folder / "evidence"
    r = json.loads((evidence / "grade.json").read_bytes())
    if r["status"] in ("runtime_error", "invalid_artifact", "physical_failure"):
        return dict(status=r["status"], reason=r.get("reason"))
    require(
        r["protocol"] == PROTOCOL and r["task"] == bench.key and r["engines"] == TARGET, "identity"
    )
    require(r["project_sha256"] == bench.source["digest"], "project")
    choices, digest = read_changes(bench.circuit, folder / "changes.json")
    require(digest == r["submitted_sha256"] and choices == case["choices"], "submission")
    hashes = {}
    for p in evidence.rglob("*"):
        require(not p.is_symlink(), "linked_evidence")
        if p.is_file() and p != evidence / "grade.json":
            hashes[p.relative_to(evidence).as_posix()] = sha256(p.read_bytes()).hexdigest()
    require(hashes == r["artifacts"], "artifacts")
    board = evidence / "project" / bench.source["source"]["board"].split("/", 1)[1]
    actual = r["physical"]
    require(
        actual["clean_delta"] and not (actual["errors"] or actual["opens"] or actual["parity"]),
        "physical",
    )
    require(sha256(board.read_bytes()).hexdigest() == r["saved_sha256"], "saved")
    require(
        actual["protected"] == r["baseline"]["protected"] == preserved_digest(bench.circuit, board),
        "preservation",
    )
    require(
        actual["warning_signature"]
        == r["baseline"]["warning_signature"]
        == warning_signature(board.parent),
        "warnings",
    )
    drc = json.loads((board.parent / "scan.drc.json").read_bytes())
    erc = json.loads((board.parent / "scan.erc.json").read_bytes())
    require(
        not drc["unconnected_items"] and not drc["schematic_parity"] and erc["sheets"],
        "native_reports",
    )
    for key, items in (
        ("drc", drc["violations"]),
        ("erc", [v for s in erc["sheets"] for v in s["violations"]]),
    ):
        require(not any(v.get("excluded") for v in items), "excluded")
        counts = Counter(v["severity"] + "/" + v["type"] for v in items)
        require(counts == actual[key] == bench.source[key], "unexpected_issues")
    devices = extract(bench, board, choices)
    require({k: list(v) for k, v in devices.items()} == actual["devices"], "extraction")
    text, probes = (spice.deck if bench.dynamic else dc_deck)(bench.circuit, devices)
    require(text.encode() == (evidence / "test.cir").read_bytes(), "simulator_input")
    data = spice.measurements((evidence / "simulation.log").read_text(encoding="utf8"), probes)
    compact = dict(status="measured", values=[v for *_, v in data])
    item = _result(bench, case, compact)
    require(
        all(
            r[k] == item[k]
            for k in ("passed", "status", "worst_margin", "gates", "edit_count", "distinct_labels")
        ),
        "regrade",
    )
    require(r["measurements"] == assess(bench.circuit, data)["measurements"], "measurements")
    return compact


def _result(bench, case, record):
    row = dict(**case, status=record["status"], passed=None)
    if row["status"] != "measured":
        require(
            row["status"]
            in (
                "runtime_error",
                "archive_error",
                "missing",
                "physical_failure",
                "invalid_artifact",
            ),
            "status",
        )
        return dict(**row, reason=record.get("reason"))
    task = bench.circuit
    choices = case["choices"]
    devices = {p.ref: (choices[p.ref], p.a, p.b) for p in task.parts}
    _, probes = (spice.deck if bench.dynamic else dc_deck)(task, devices)
    samples = [(*probe, v) for probe, v in zip(probes.values(), record["values"], strict=True)]
    result = assess(task, samples)
    criteria = gates(bench, result["measurements"], devices)
    expected = predicted(bench, choices)
    maxima = {}
    differences = []
    for s, label, check, value in samples:
        require(type(value) in (int, float), "value")
        estimate = expected.pop((s, label, check))
        err = abs(estimate - value)
        kind = "isupply" if check.signal == "isupply" else "vout"
        maxima[kind] = max(err, maxima.get(kind, 0))
        if err > ABSOLUTE_ERROR[kind] or (check.low <= estimate <= check.high) != (
            check.low <= value <= check.high
        ):
            differences.append(
                dict(
                    scenario=s,
                    corner=label,
                    signal=check.signal,
                    us=check.us,
                    actual=value,
                    predicted=estimate,
                )
            )
    require(not expected, "coverage")
    status = result["status"]
    if result["passed"] and not criteria["part_variety"]:
        status = "parts_failure"
    row.update(
        status=status,
        passed=all(criteria.values()),
        gates=criteria,
        distinct_labels=len(set(choices.values())),
        worst_margin=result["worst_margin"],
        edit_count=sum(task.initial[k] != v for k, v in choices.items()),
        probes=len(samples),
        max_error=maxima,
        disagreements=differences,
        failing_samples=sum(not s["passed"] for s in result["measurements"]),
    )
    return row


def _match(row):
    if row["passed"] is None or row["disagreements"]:
        return False
    arm = row["arm"]
    if arm.startswith("fault_"):
        return [k for k, v in row["gates"].items() if not v] == [arm.removeprefix("fault_")]
    if arm == "local":
        return True
    return row["passed"] == (arm != "unchanged")


def summarize(spec, rows):
    results = []
    for case, record in zip(spec["cases"], rows, strict=True):
        require((case["task"], case["arm"]) == (record["task"], record["arm"]), "order")
        results.append(_result(BOARDS[case["task"]], case, record))
    counts = Counter(r["status"] for r in results)
    unique = {(row["task"], tuple(sorted(row["choices"].items()))) for row in results}
    by_arm = {a: sum(r["passed"] is True and r["arm"] == a for r in results) for a in ARMS}
    return dict(
        protocol=PROTOCOL,
        engines=TARGET,
        projects=spec["projects"],
        agent=spec["agent"],
        submissions_per_trial=spec["budget"],
        runs=len(rows),
        distinct_designs=len(unique),
        accepted=all(map(_match, results)),
        counts=dict(counts),
        passes=by_arm,
        probes=sum(r.get("probes", 0) for r in results),
        rows=results,
    )


def audit(archive, out):
    spec = study()
    require(
        json.loads((archive / "plan.json").read_bytes()) == dict(**spec, engines=TARGET), "plan"
    )
    require(
        not out.resolve().is_relative_to(archive.resolve()), "Separate audit directory required"
    )
    rows = []
    for case in spec["cases"]:
        key, arm = case["task"], case["arm"]
        folder = archive / key / arm
        try:
            if not (folder / "evidence" / "grade.json").exists():
                raw = dict(status="missing")
            else:
                raw = _intake(folder, BOARDS[key], case)
        except (
            OSError,
            ValueError,
            KeyError,
            IndexError,
            TypeError,
            ParseError,
            spice.SimulatorError,
        ) as exc:
            raw = dict(
                status="archive_error",
                reason=str(exc)
                if type(exc) is ValueError and str(exc).isidentifier()
                else type(exc).__name__,
            )
        rows.append(dict(task=key, arm=arm, **raw))
    result = summarize(spec, rows)
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "measurements.json", rows)
    result["measurements_sha256"] = sha256((out / "measurements.json").read_bytes()).hexdigest()
    write_json(out / "summary.json", result)
    return result


def check(archive):
    data = (archive / "measurements.json").read_bytes()
    result = summarize(study(), json.loads(data))
    result["measurements_sha256"] = sha256(data).hexdigest()
    require(json.loads((archive / "summary.json").read_bytes()) == result, "summary")
    return result
