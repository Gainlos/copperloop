"""Generate both directions independently and retain native verification receipts."""

import argparse
import tempfile
from pathlib import Path

from ci import leverboard, leverlab
from copperloop.docking.contract import pin
from copperloop.leverboard import runner as fixture
from copperloop.netboard import build
from copperloop.netwindow import runner as window
from copperloop.revision import core
from copperloop.transferlab.contract import need

BASE = Path(__file__).resolve().parents[1] / "docs/evaluation"


def produce(source, out, reverse):
    doc = fixture.load(BASE / "v89")
    files = fixture.saved(doc, source, 2)
    stock = doc["stock"]
    spec = window.load(BASE / "v104")[0]
    tasks = list(enumerate(spec["jobs"], 1))
    row, visible = leverlab.context()
    need(pin(build.parts.catalog(visible)) == pin(stock), "catalog")
    core._fresh(out, (source, BASE.parent, BASE.parents[1] / "src", BASE.parents[1] / "ci"))
    need(".." not in out.parts, "out")
    out.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as tmp:
        docker = leverlab.public.Docker(Path(tmp))
        for n, (topology, design) in tasks[::-1] if reverse else tasks:
            label = f"N{n:02d}"
            path = out / label
            path.mkdir()
            saved = build.generate(files, stock, design, topology)
            core._write_snapshot(path / "project", saved)
            blobs = core._read_snapshot(path / "project", core._index(saved))
            reports = leverboard.verify(docker, row, blobs)
            record = dict(files=core._index(blobs), reports=reports)
            core._write_record(path / "native.json", record)
            print(
                label,
                pin(record)[:12],
                [(r["version"], r["opens"], len(r["errors"]), r["parity"]) for r in reports],
                flush=True,
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("out", type=Path)
    p.add_argument("--reverse", action="store_true")
    args = p.parse_args()
    produce(args.source, args.out, args.reverse)
