"""Rebuild the two designs selected by archived voltage measurement procedures."""

import argparse
import tempfile
from pathlib import Path

from ci import leverboard, leverlab
from copperloop.marginaudit import runner as package
from copperloop.netboard import recover
from copperloop.revision import core
from copperloop.transferlab.contract import need

BASE = Path(__file__).resolve().parents[1] / "docs/evaluation"


def produce(source, out):
    core._fresh(out, (source, BASE.parent, BASE.parents[1] / "src", BASE.parents[1] / "ci"))
    need(".." not in out.parts, "output")
    study = package.load(BASE / "v114")["results"]["lever"]
    catalog = {key: d for kind, key, d in package.t.s.population() if kind == "lever"}
    assembly = recover.source(BASE, source)
    row, _ = leverlab.context()
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        docker = leverlab.public.Docker(Path(tmp))
        for arm in ("sample", "reserve"):
            decision = study[arm]["decisions"]["lever"]
            name = decision["selected"]
            target = out / name
            files = recover.build.generate(*assembly, catalog[name], recover.nodes.TOPOLOGIES[0])
            core._write_snapshot(target / "project", files)
            saved = core._read_snapshot(target / "project", core._index(files))
            check = recover.inspect(saved, *assembly)
            reports = leverboard.verify(docker, row, saved)
            core._write_record(
                target / "native.json", dict(files=core._index(saved), reports=reports)
            )
            need(min(check["margins"][:7]) == decision["actual"], "margin")
            print(
                name,
                check["design"],
                decision["actual"],
                recover.native(reports, check["pinout"]),
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("out", type=Path)
    args = parser.parse_args()
    produce(args.source, args.out)
