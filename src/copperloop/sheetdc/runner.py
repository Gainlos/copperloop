"""Archive queries never invoke KiCad. Replay copies only the pinned project."""

import json
from pathlib import Path

from ..docking import contract
from ..revision import core
from ..transferlab.contract import need
from . import audit, measure, native


def arguments(cmd):
    sub = cmd.add_parser(
        "sheetdc", help="Measure DC loading and four-wire pickup sensitivity"
    ).add_subparsers(dest="action", required=True)
    for key in ("check", "report", "inspect", "replay"):
        p = sub.add_parser(key)
        p.add_argument("archive", type=Path)
        if key == "inspect":
            p.add_argument("case", choices=native.CASES)
        if key == "replay":
            p.add_argument("project", type=Path)
        if key in ("report", "replay"):
            p.add_argument("--out", required=True, type=Path)


def experiment(folder, project, out):
    try:
        import scipy
    except ImportError as exc:
        raise ValueError("install copperloop[instruments] to run the sparse solver") from exc
    need(".." not in out.parts, "path")
    core._fresh(out, (folder.parent, project))
    data = native.files(folder.parent / "v72", project)
    out.mkdir(parents=True)
    cache = {}
    cases = []
    core._write_record(out / "start.json", audit.specification(folder))
    for name in native.CASES:
        r = measure.study(data, name, cache)
        cases.append(r)
        core._write_record(out / (name + ".json"), r)
    fresh = dict(scipy=scipy.__version__, cases=cases, cache=cache)
    core._write_record(out / "raw.json", fresh)
    # Validate the actual serialized artifact, including NumPy to JSON coercions.
    return core._read_record(out / "raw.json")


def run(a):
    record = audit.load(a.archive)
    if a.action == "inspect":
        return next(t for t in record["data"]["cases"] if t["case"] == a.case)
    if a.action == "report":
        from .dashboard import render

        need(".." not in a.out.parts, "path")
        core._fresh(a.out, (a.archive.parent,))
        with a.out.open("x", encoding="utf-8") as stream:
            stream.write(render(record))
    if a.action == "replay":
        fresh = experiment(a.archive, a.project, a.out)
        result = audit.summary(fresh)
        return dict(
            summary=result,
            identical_record=contract.pin(fresh) == contract.pin(record["data"]),
            same_estimates=contract.pin(result) == contract.pin(record["summary"]),
            adopted=False,
        )
    return record["summary"]


def main(args):
    print(json.dumps(run(args), sort_keys=True, allow_nan=False))
    return 0
