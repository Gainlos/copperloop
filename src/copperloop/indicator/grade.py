"""Physical first, then test the measured component and LED orientation at the rail."""

import shutil
from xml.etree.ElementTree import ParseError

from ..corpus.networks import native
from ..design.grade import hashes
from ..functional import grade, spice
from ..functional.fixture import InvalidArtifact
from . import electrical, patch, physical, render
from .spec import PROTOCOL


def result(checks, behavior):
    measurable = all(checks["gates"].values())
    if measurable != (behavior is not None):
        raise ValueError("Measurement coverage")
    if not checks["gates"]["added"]:
        status = "missing_feature"
    elif not measurable:
        status = "physical_failure"
    elif not behavior["gates"]["stock"]:
        status = "procurement_failure"
    elif not all(behavior["gates"].values()):
        status = "electrical_failure"
    else:
        status = "pass"
    return dict(status=status, passed=status == "pass", physical=checks, electrical=behavior)


def evaluate(order, demos, source, out, *, prepared=None, versions=None):
    if out.resolve().is_relative_to((demos / order.project.family).resolve()):
        raise ValueError("Keep the source project read-only")
    out.mkdir(parents=True, exist_ok=False)
    record = dict(
        protocol=PROTOCOL,
        task=order.key,
        status="runtime_error",
        passed=None,
        project_sha256=order.project.source["digest"],
    )
    try:
        data, record["submitted_sha256"] = patch.read(source)
        record["engines"] = versions or grade.engines()
        original, before, snapshot = prepared or physical.start(order, demos, out / "pristine")
        shutil.copytree(original.parent, out / "project")
        board = out / "project" / original.name
        if data:
            render.apply(order, board, data)
        native(board, match_by_pins=True)
        checks = physical.inspect(order, board, before, snapshot, data)
        behavior = None
        if all(checks["gates"].values()):
            behavior = electrical.simulate(order, **checks["devices"], out=out)
        record.update(result(checks, behavior))
    except InvalidArtifact as exc:
        record.update(status="invalid_artifact", passed=False, reason=str(exc))
    except spice.SimulatorError as exc:
        record["reason"] = str(exc)
    except (ValueError, OSError, RuntimeError, KeyError, IndexError, TypeError, ParseError) as exc:
        record["reason"] = "kicad_timeout" if "timed out" in str(exc) else type(exc).__name__
    record["artifacts"] = hashes(out)
    grade.write_json(out / "grade.json", record)
    return record
