"""Evaluate a saved, physically verified front end and a bounded instruction stream."""

from hashlib import sha256

from ..design import grade, physical
from ..design.contract import read
from ..functional import spice
from ..functional.grade import write_json
from . import behavior, cpu, waveform
from .spec import BOARD, KEY, PROTOCOL

PROGRAM = "firmware.hex"
DESIGN = "design.json"


def evaluate(source, out, *, versions=None):
    if out.resolve().is_relative_to(source.resolve()):
        raise ValueError("Choose a private output directory outside the participant directory")
    out.mkdir(parents=True, exist_ok=False)
    record = dict(protocol=PROTOCOL, task=KEY, passed=None, status="runtime_error")
    try:
        if not source.is_dir() or source.is_symlink():
            raise cpu.CodeError("invalid_submission_directory")
        program, record["program_sha256"] = cpu.read(source / PROGRAM)
        record["words"] = len(program)
        board = grade.evaluate(BOARD, source / DESIGN, out / "board", versions=versions)
        record["hardware"] = {
            k: board.get(k)
            for k in (
                "task",
                "passed",
                "status",
                "gates",
                "quality",
                "reason",
                "submitted_sha256",
                "engines",
            )
        }
        if board["passed"] is None:
            record["reason"] = "board_engine"
        elif not board["passed"]:
            record.update(passed=False, status="hardware_failure")
        else:
            data, digest = read(source / DESIGN)
            if digest != board["submitted_sha256"]:
                raise ValueError("Input changed during grading")
            native, task = physical.inspect(BOARD, data, out / "board")
            if native != board["physical"] or not all(physical.gates(native).values()):
                raise ValueError("Unverified hardware")
            measurements = waveform.run(task, out / "waves")
            result, events = behavior.execute(program, task, measurements)
            write_json(out / "events.json", events)
            record.update(
                passed=result["passed"],
                status="pass" if result["passed"] else "behavior_failure",
                behavior=result,
            )
    except cpu.CodeError as exc:
        status = "budget_exhausted" if str(exc) == "instruction_budget" else "invalid_firmware"
        record.update(passed=False, status=status, reason=str(exc))
    except spice.SimulatorError as exc:
        record["reason"] = str(exc)
    except (OSError, RuntimeError, KeyError, ValueError, TypeError, IndexError) as exc:
        record["reason"] = type(exc).__name__
    record["artifacts"] = grade.hashes(out)
    record["files_sha256"] = sha256(
        "".join(k + v for k, v in sorted(record["artifacts"].items())).encode()
    ).hexdigest()
    write_json(out / "grade.json", record)
    return record
