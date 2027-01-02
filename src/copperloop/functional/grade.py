"""Grade only KiCad-saved artifacts, never a proposed value map or agent narrative."""

import json
import math
import re
from collections import Counter
from hashlib import sha256
from pathlib import Path
from tempfile import TemporaryDirectory

from ..board import refill
from ..real.dataset import error_counts
from ..trial import kicad_version
from . import spice
from .fixture import InvalidArtifact, extract, read_submission
from .spec import PROTOCOL, corners


def write_json(path, data):
    with path.open("x", encoding="utf8") as stream:
        json.dump(data, stream, allow_nan=False, indent=2)
        stream.write("\n")


def engines():
    with TemporaryDirectory() as tmp:
        native = kicad_version()
        if not re.fullmatch(r"10\.0\.8(?:[-+.]\S+)?", native):
            raise RuntimeError("passive_protocol_requires_kicad_10_0_8")
        sim = spice.version(Path(tmp))
        if sim != "44.2":
            raise spice.SimulatorError("passive_protocol_requires_ngspice_44_2")
    return {"kicad": native, "ngspice": sim}


def assess(task, values):
    expected = {
        (scene.key, label, check)
        for scene in task.scenarios
        for label, _ in corners(task)
        for check in scene.checks
    }
    probes = []
    for scene, label, check, value in values:
        key = (scene, label, check)
        if key not in expected or not math.isfinite(value):
            raise spice.SimulatorError("unexpected_probe")
        expected.remove(key)
        gap = min(value - check.low, check.high - value)
        probes.append(
            dict(
                scenario=scene,
                corner=label,
                signal=check.signal,
                us=check.us,
                low=check.low,
                high=check.high,
                value=value,
                passed=gap >= 0,
                margin=gap / (check.high - check.low),
            )
        )
    if expected:
        raise spice.SimulatorError("missing_probe")
    passed = all(p["passed"] for p in probes)
    return dict(
        status="pass" if passed else "electrical_failure",
        passed=passed,
        nominal_passed=all(p["passed"] for p in probes if p["corner"] == "nominal"),
        worst_margin=min(p["margin"] for p in probes),
        measurements=probes,
    )


def _native(task, data, choices, folder, versions, report):
    board = folder / "submission.kicad_pcb"
    board.write_bytes(data)
    report.update(engines=versions or engines(), submitted_sha256=sha256(data).hexdigest())
    drc = refill(board)
    errors, opens = error_counts(drc)
    report["drc"] = dict(
        errors=errors,
        opens=opens,
        excluded=sum(bool(v.get("excluded")) for v in drc["violations"]),
        warnings=dict(Counter(v["type"] for v in drc["violations"] if v["severity"] == "warning")),
    )
    if errors or opens or report["drc"]["excluded"]:
        report.update(status="physical_failure", passed=False)
        return
    records = extract(task, board, choices)
    report["devices"] = records
    report.update(assess(task, spice.simulate(task, records, folder)))


def grade(task, source: Path, out: Path, *, versions=None):
    out.mkdir(exist_ok=False, parents=True)
    report = dict(protocol=PROTOCOL, task=task.key, passed=None, measurements=[])
    try:
        data, choices = read_submission(task, source)
        _native(task, data, choices, out, versions, report)
    except InvalidArtifact as exc:
        report.update(status="invalid_artifact", passed=False, reason=str(exc))
    except spice.SimulatorError as exc:
        report.update(status="runtime_error", reason=str(exc))
    except (OSError, RuntimeError, ValueError, KeyError, IndexError, TypeError) as exc:
        reason = type(exc).__name__
        if isinstance(exc, RuntimeError):
            reason = "kicad_timeout" if "timed out" in str(exc) else "kicad_unavailable_or_failed"
        report.update(status="runtime_error", reason=reason)
    report["artifacts"] = {
        p.name: sha256(p.read_bytes()).hexdigest()
        for p in sorted(out.iterdir())
        if p.is_file() and not p.is_symlink()
    }
    write_json(out / "grade.json", report)
    return report
