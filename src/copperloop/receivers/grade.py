"""Independent grading of a receiver work order on a private native project copy."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import ParseError

from ..functional import grade, spice
from ..functional.fixture import InvalidArtifact
from ..sense.artifact import read_changes
from .artifacts import inspect, prepare, rewrite
from .simulation import run
from .spec import PROTOCOL


def baseline(bench, root):
    with TemporaryDirectory() as tmp:
        board = prepare(bench, root, Path(tmp) / "source")
        original = inspect(bench, board, bench.circuit.initial)
        if not original["clean_delta"]:
            raise ValueError("Pristine warnings or conditions changed")
    return {k: original[k] for k in ("protected", "warning_signature")}


def gates(bench, measurements, records):
    count = len({value for value, _, _ in records.values()})
    return dict(
        voltage=all(p["passed"] for p in measurements if p["signal"] != "isupply"),
        current=all(p["passed"] for p in measurements if p["signal"] == "isupply"),
        part_variety=bench.max_labels is None or count <= bench.max_labels,
    )


def _grade(bench, root, out, choices, original, report):
    board = prepare(bench, root, out / "project")
    task = bench.circuit
    rewrite(bench, board, choices)
    actual = inspect(bench, board, choices)
    report.update(
        physical=actual, baseline=original, saved_sha256=sha256(board.read_bytes()).hexdigest()
    )
    if not actual["clean_delta"] or any(actual[k] != v for k, v in original.items()):
        report.update(passed=False, status="physical_failure")
        return
    records = actual["devices"]
    observed = run(bench, records, out)
    result = grade.assess(task, observed)
    report.update(result)
    report["gates"] = gates(bench, result["measurements"], records)
    report["distinct_labels"] = len(set(choices.values()))
    if result["passed"] and not report["gates"]["part_variety"]:
        report.update(passed=False, status="parts_failure")


def evaluate(bench, root, source, out, *, versions=None, original=None):
    if out.resolve().is_relative_to((root / bench.family).resolve()):
        raise ValueError("Keep the pinned project read-only")
    out.mkdir(parents=True, exist_ok=False)
    result = dict(
        protocol=PROTOCOL,
        task=bench.key,
        family=bench.family,
        project_sha256=bench.source["digest"],
        status="runtime_error",
        passed=None,
        measurements=[],
    )
    try:
        choices, result["submitted_sha256"] = read_changes(bench.circuit, source)
        result["engines"] = versions or grade.engines()
        result["edit_count"] = sum(v != bench.circuit.initial[k] for k, v in choices.items())
        _grade(bench, root, out, choices, original or baseline(bench, root), result)
    except InvalidArtifact as exc:
        result.update(status="invalid_artifact", passed=False, reason=str(exc))
    except spice.SimulatorError as exc:
        result["reason"] = str(exc)
    except (ValueError, RuntimeError, OSError, TypeError, KeyError, IndexError, ParseError) as exc:
        result["reason"] = "kicad_timeout" if "timed out" in str(exc) else type(exc).__name__
        if type(exc) is ValueError and str(exc) in {
            "Source project digest mismatch",
            "Pristine warnings or conditions changed",
            "Signal boundary changed",
            "Value readback mismatch",
            "Schematic and layout part mismatch",
            "Schematic and pad net mismatch",
        }:
            result["reason"] = str(exc)
    result["artifacts"] = {
        p.relative_to(out).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in sorted(out.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }
    grade.write_json(out / "grade.json", result)
    return result
