"""Mechanical, functional and procurement evidence from one coupled project."""

from xml.etree.ElementTree import ParseError

from ..design.grade import hashes
from ..functional import grade, spice
from ..functional.fixture import InvalidArtifact
from ..suite.pack import digest, require
from . import bench, physical, spec


def extract(physical_result):
    items = physical_result["devices"]
    require(set(items) == set(spec.REFS), "Expected six components")
    return items["R3"][1], {ref: parts[0] for ref, parts in items.items()}


def result(board, values):
    measurable = all(board["gates"].values())
    require(measurable == bool(values), "Measurement coverage")
    behavior = procurement = None
    if not board["gates"]["added"]:
        status = "missing_feature"
    elif not measurable:
        status = "physical_failure"
    else:
        tap, bom = extract(board)
        behavior = bench.score(tap, bom, values)
        procurement = spec.purchase(bom)
        if behavior["disagreements"]:
            status = "verification_conflict"
        elif not all(behavior["gates"].values()):
            status = "electrical_failure"
        elif procurement["shortage"] or not procurement["within_budget"]:
            status = "procurement_failure"
        else:
            status = "pass"
    return dict(
        status=status,
        passed=None if status == "verification_conflict" else status == "pass",
        physical=board,
        electrical=behavior,
        purchase=procurement,
    )


def evaluate(source, out, *, before=None, versions=None):
    out.mkdir(exist_ok=False, parents=True)
    record = dict(
        protocol=spec.PROTOCOL,
        task=spec.KEY,
        status="runtime_error",
        passed=None,
        requirements_sha256=digest(spec.public()),
    )
    try:
        data, record["submitted_sha256"] = physical.read_patch(source)
        record["engines"] = versions or grade.engines()
        baseline = before or physical.original(out / "before")
        project = out / "project"
        project.mkdir()
        physical.create(data, project)
        physical.native.execute(project)
        board = physical.inspect(data, project, baseline)
        values = []
        if all(board["gates"].values()):
            values = bench.measure(out, board["devices"])
        record.update(result(board, values))
    except InvalidArtifact as exc:
        record.update(status="invalid_artifact", passed=False, reason=str(exc))
    except spice.SimulatorError as exc:
        record["reason"] = str(exc)
    except (
        ValueError,
        OSError,
        RuntimeError,
        KeyError,
        TypeError,
        IndexError,
        ParseError,
        ArithmeticError,
    ) as exc:
        record["reason"] = "kicad_timeout" if "timed out" in str(exc) else type(exc).__name__
    record["artifacts"] = hashes(out)
    grade.write_json(out / "grade.json", record)
    return record
