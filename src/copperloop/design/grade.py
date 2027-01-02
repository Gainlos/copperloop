"""One immutable single-file design, with private compilation and native replay."""

from hashlib import sha256
from xml.etree.ElementTree import ParseError

from ..functional import grade, spice
from ..functional.fixture import InvalidArtifact
from . import bench, physical, render
from .contract import PROTOCOL, read


def hashes(out):
    result = {}
    for p in sorted(out.rglob("*")):
        if p.is_symlink():
            raise ValueError("linked_evidence")
        if p.is_file() and p != out / "grade.json":
            result[p.relative_to(out).as_posix()] = sha256(p.read_bytes()).hexdigest()
    return result


def result(design, native, electrical=None):
    gates = physical.gates(native)
    measurable = all(value for name, value in gates.items() if name != "procurement")
    if measurable != (electrical is not None):
        raise ValueError("measurement_coverage")
    gates["behavior"] = electrical["passed"] if measurable else None
    quality = dict(
        components=len(design["netlist"]),
        unit_cents=native["purchase"]["unit_cents"],
        trace_mm=native["geometry"]["trace_mm"],
        worst_margin=electrical["worst_margin"] if measurable else None,
    )
    if not measurable:
        status = "physical_failure"
    elif not gates["procurement"]:
        status = "procurement_failure"
    elif not gates["behavior"]:
        status = "electrical_failure"
    else:
        status = "pass"
    return dict(
        status=status,
        passed=all(gates.values()),
        quality=quality,
        gates=gates,
        physical=native,
        electrical=electrical,
    )


def evaluate(brief, source, out, *, versions=None):
    out.mkdir(exist_ok=False, parents=True)
    record = dict(protocol=PROTOCOL, task=brief.key, passed=None, status="runtime_error")
    try:
        data, record["submitted_sha256"] = read(source)
        record["engines"] = versions or grade.engines()
        render.create(brief, data, out)
        physical.execute(out)
        native, task = physical.inspect(brief, data, out)
        behavior = None
        if all(v for k, v in physical.gates(native).items() if k != "procurement"):
            behavior = grade.assess(task, bench.simulate(task, out))
        record.update(result(data, native, behavior))
    except InvalidArtifact as exc:
        record.update(status="invalid_artifact", passed=False, reason=str(exc))
    except spice.SimulatorError as exc:
        record["reason"] = str(exc)
    except (ValueError, OSError, KeyError, IndexError, TypeError, RuntimeError, ParseError) as exc:
        record["reason"] = "kicad_timeout" if "timed out" in str(exc) else type(exc).__name__
    record["artifacts"] = hashes(out)
    grade.write_json(out / "grade.json", record)
    return record
