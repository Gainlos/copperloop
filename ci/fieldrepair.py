"""Recheck both inputs and saved outputs, once per distinct project hash."""

import argparse
import tempfile
from pathlib import Path

from ci import leverboard, leverlab, pcba_hub, pcba_hub_eco
from copperloop.docking.contract import pin
from copperloop.fieldrepair import batch, service
from copperloop.revision import core
from copperloop.transferlab.contract import need

BASE = Path(__file__).resolve().parents[1] / "docs/evaluation"


def members(root, spec, batches):
    for key in service.KEYS:
        job = spec["inputs"][key]
        yield root / pin(job["files"]), job
    for folder in batches:
        for k in service.KEYS:
            for name in service.METHODS:
                path = folder / (k + "-" + name)
                rec = core._read_record(path / "trial.json")
                need(rec["protocol"] == pin(spec), "record")
                if rec["delivery"]:
                    yield path / "project", rec["delivery"]


def native(root, batches, lever, dock, output):
    spec = core._read_record(BASE / "v102/protocol.json")
    need(
        pin(spec) == "0a696dc81ebe18c4c9261fa0cb45d92f39d3fd349c547e835e6ff8798c44b00f", "protocol"
    )
    source = batch.projects.sources(BASE, lever, dock)
    core._fresh(
        output,
        (BASE.parent, root, *batches, lever, dock, BASE.parents[1] / "src", BASE.parents[1] / "ci"),
    )
    need(".." not in output.parts, "output")
    output.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        docker = leverlab.public.Docker(Path(tmp))
        row, _ = leverlab.context()
        dock_row, _ = pcba_hub.context()
        for path, info in members(root, spec, batches):
            files = core._read_snapshot(path, info["files"])
            slot = output / (pin(info["files"]) + ".json")
            if slot.exists():
                continue
            case = batch.read(info["case"], source, files)
            need(pin(case) == pin(info["case"]), "real project")
            if case[0] == "lever":
                reports = leverboard.verify(docker, row, files)
            else:
                reports = pcba_hub_eco.native(docker, dock_row["contract"], files)
            core._write_record(slot, dict(files=info["files"], reports=reports))
            batch.projects.verify_native(BASE, case, reports)
            print(
                case[1],
                slot.stem[:10],
                [(r["version"], r["opens"], len(r["errors"])) for r in reports],
                flush=True,
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("inputs", type=Path)
    p.add_argument("batches", nargs=2, type=Path)
    p.add_argument("lever", type=Path)
    p.add_argument("dock", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    native(a.inputs, a.batches, a.lever, a.dock, a.out)
