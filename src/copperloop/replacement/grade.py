"""Grade the two CSV artifacts on pristine copies. No submitted KiCad assets are executed."""

import shutil
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree.ElementTree import ParseError

from ..corpus.networks import native
from ..design.grade import hashes
from ..functional import grade, spice
from ..functional.fixture import InvalidArtifact
from ..indicator import physical, render
from ..indicator.spec import ORDERS
from ..suite.pack import digest, require
from . import assembly, assessment, spec


def separate(demos, out):
    for order in ORDERS.values():
        require(
            not out.resolve().is_relative_to((demos / order.project.family).resolve()),
            "Keep the source projects read-only",
        )


def prepare(demos, root):
    root.mkdir()
    return {k: physical.start(order, demos, root / k) for k, order in ORDERS.items()}


def inspect(key, prepared, folder, *, replay=False):
    order = ORDERS[key]
    base = spec.BASES[key]
    original, before, snapshot = prepared[key]
    board = folder / original.name
    if not replay:
        shutil.copytree(original.parent, folder)
        render.apply(order, board, base["patch"])
        native(board, match_by_pins=True)
    report = physical.inspect(order, board, before, snapshot, base["patch"])
    require(
        all(report["gates"].values()) and report["saved_sha256"] == base["saved_sha256"],
        "working_assembly_changed",
    )
    lands = assembly.pads(board)
    require(lands == assembly.expected(key), "land_positions_changed")
    return dict(
        pads=lands,
        saved_sha256=report["saved_sha256"],
        physical_sha256=digest(report),
        resistor=report["devices"]["resistor"],
    )


def export(demos, out, starter):
    separate(demos, out)
    out.mkdir(exist_ok=False, parents=True)
    with TemporaryDirectory() as tmp:
        prepared = prepare(demos, Path(tmp) / "original")
        for key in ORDERS:
            inspect(key, prepared, out / key)
            for filename in ["scan.erc.json", "scan.drc.json", "scan.xml"]:
                (out / key / filename).unlink()
    assembly.write(out, starter)
    grade.write_json(out / "requirements.json", spec.public())
    shutil.copyfile(Path(__file__).with_name("instruction.md"), out / "instruction.md")


def evaluate(demos, source, out, *, prepared=None, versions=None):
    separate(demos, out)
    out.mkdir(exist_ok=False, parents=True)
    report = dict(
        protocol=spec.PROTOCOL,
        task=spec.KEY,
        requirements_sha256=digest(spec.public()),
        status="runtime_error",
        passed=None,
    )
    try:
        assignment, submitted = assembly.read(source)
        report["submitted_sha256"] = submitted
        report["engines"] = versions or grade.engines()
        batch = prepared or prepare(demos, out / "original")
        physicals = {}
        results = {}
        for key in ORDERS:
            physicals[key] = inspect(key, batch, out / key)
            results[key] = assessment.branch(
                key, *assignment[key], physicals[key]["pads"], crosscheck=True, folder=out / key
            )
        report["physical"] = physicals
        report.update(assessment.verdict(assignment, results))
    except InvalidArtifact as exc:
        report.update(status="invalid_artifact", reason=str(exc), passed=False)
    except spice.SimulatorError as exc:
        report.update(reason=str(exc))
    except (OSError, ValueError, RuntimeError, TypeError, KeyError, IndexError, ParseError) as exc:
        report["reason"] = (
            str(exc) if type(exc) is ValueError and str(exc).isidentifier() else type(exc).__name__
        )
    report["artifacts"] = hashes(out)
    grade.write_json(out / "grade.json", report)
    return report
