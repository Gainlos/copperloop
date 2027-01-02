"""Physical grading of local, bounded component changes. Never accept an agent's netlist."""

from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import ParseError

from ..corpus.networks import native
from ..functional import grade, spice
from ..functional.fixture import InvalidArtifact
from .artifact import apply, prepare, preserved_digest, read_changes, recover
from .brief import PROJECT, PROTOCOL


def _physical(board):
    result = native(board)
    return {key: result[key] for key in ("errors", "opens", "drc", "erc", "parity")}


def reference(task, root):
    """Derive a platform-local post-refill digest from a fresh unmodified control."""
    with TemporaryDirectory() as temp:
        board = prepare(root, Path(temp) / "original")
        result = _physical(board)
        if any(result.values()):
            raise RuntimeError("Unexpected issues on pristine source")
        recover(task, board, board.parent / "scan.xml", task.initial)
        return preserved_digest(task, board)


def _execute(task, root, out, choices, report, before):
    board = prepare(root, out / "project")
    apply(task, board, choices)
    report["physical"] = _physical(board)
    report["protected_before"] = before
    report["protected_after"] = preserved_digest(task, board)
    report["saved_sha256"] = sha256(board.read_bytes()).hexdigest()
    if any(report["physical"].values()) or report["protected_after"] != before:
        report.update(passed=False, status="physical_failure")
        return
    devices = recover(task, board, board.parent / "scan.xml", choices)
    report["devices"] = devices
    report.update(grade.assess(task, spice.simulate(task, devices, out)))


def evaluate(task, root, submission, out, *, baseline=None, versions=None):
    if out.resolve().is_relative_to((root / "stickhub").resolve()):
        raise ValueError("Keep the source project read-only")
    out.mkdir(parents=True, exist_ok=False)
    result = dict(
        task=task.key,
        protocol=PROTOCOL,
        project_sha256=PROJECT,
        status="runtime_error",
        passed=None,
        measurements=[],
    )
    try:
        choices, result["submitted_sha256"] = read_changes(task, submission)
        result["engines"] = versions or grade.engines()
        result["edit_count"] = sum(label != task.initial[ref] for ref, label in choices.items())
        _execute(task, root, out, choices, result, baseline or reference(task, root))
    except InvalidArtifact as exc:
        result.update(passed=False, status="invalid_artifact", reason=str(exc))
    except spice.SimulatorError as exc:
        result.update(reason=str(exc))
    except (ValueError, RuntimeError, ParseError, KeyError, IndexError, TypeError, OSError) as exc:
        result.update(reason="kicad_timeout" if "timed out" in str(exc) else type(exc).__name__)
    result["artifacts"] = {
        p.relative_to(out).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in sorted(out.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }
    grade.write_json(out / "grade.json", result)
    return result
