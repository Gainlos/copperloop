"""Bind a diagnostic task to a saved development project. No external grading."""

import argparse
import tempfile
from pathlib import Path

from ci import leverboard, leverlab, pcba_hub, pcba_hub_eco
from copperloop.probework import projects as p

BASE = Path(__file__).resolve().parents[1] / "docs/evaluation"


def prepare(out, lever, dock):
    source = p.sources(BASE, lever, dock)
    p.core._fresh(out, (BASE.parent, lever, dock, BASE.parents[1] / "src", BASE.parents[1] / "ci"))
    p.need(".." not in out.parts, "folder")
    out.mkdir(parents=True)
    index = {}
    for k in p.KEYS:
        files = p.generate(source, p.CASES[k])
        ids = p.core._index(files)
        path = out / p.pin(ids)
        if not path.exists():
            p.core._write_snapshot(path, files)
        actual = p.core._read_snapshot(path, ids)
        design = p.read(source, actual, k)
        index[k] = dict(case=design, files=ids)
    p.need(len({p.pin(v["files"]) for v in index.values()}) == 11, "projects")
    p.core._write_record(out / "index.json", index)


def native(root, output, lever, dock):
    source = p.sources(BASE, lever, dock)
    p.core._fresh(
        output, (BASE.parent, root, lever, dock, BASE.parents[1] / "src", BASE.parents[1] / "ci")
    )
    p.need(".." not in output.parts, "destination")
    index = p.core._read_record(root / "index.json")
    output.mkdir(parents=True)
    with tempfile.TemporaryDirectory() as temp:
        docker = leverlab.public.Docker(Path(temp))
        row, _ = leverlab.context()
        dock_row, _ = pcba_hub.context()
        for k in p.KEYS:
            entry = index[k]
            files = p.core._read_snapshot(root / p.pin(entry["files"]), entry["files"])
            case = p.read(source, files, k)
            receipt = output / (p.pin(entry["files"]) + ".json")
            if receipt.exists():
                continue
            if case[0] == "lever":
                reports = leverboard.verify(docker, row, files)
            else:
                reports = pcba_hub_eco.native(docker, dock_row["contract"], files)
            p.core._write_record(receipt, dict(files=entry["files"], reports=reports))
            p.verify_native(BASE, case, reports)
            print(k, [(r["version"], r["opens"], len(r["errors"])) for r in reports], flush=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("lever", type=Path)
    parser.add_argument("dock", type=Path)
    parser.add_argument("root", type=Path)
    parser.add_argument("--native", type=Path)
    a = parser.parse_args()
    if a.native:
        native(a.root, a.native, a.lever, a.dock)
    else:
        prepare(a.root, a.lever, a.dock)
