"""Rebuild every distinct minimum-change project from frozen files before verification."""

import argparse
import tempfile
from pathlib import Path

from ci import pcba_hub as hub
from ci import pcba_hub_eco as tools
from copperloop.docking.contract import pin
from copperloop.hubeco import runner as design
from copperloop.revision import core
from copperloop.servicebench import matrix, policy, revision


def accepted():
    stock = list(policy.options(2))
    result = {}
    for point in policy.SELECTED.values():
        ok = matrix.outcomes(policy.conditions(point), stock)
        viable = [
            policy.changes(row)
            for row, marks in zip(stock, ok, strict=True)
            if all(n >= 0 for n in marks)
        ]
        for delta in viable:
            if len(delta) == len(viable[0]):
                result[pin(delta)] = delta
    return result


def execute(source, out):
    root = Path(__file__).resolve().parents[1]
    prior = design.load(root / "docs/evaluation/v81")["measured"]
    files = core._read_snapshot(source, prior["summary"]["files"])
    core._fresh(out, (source, root / "docs", root / "src", root / "ci"))
    out.mkdir(parents=True)
    row, _ = hub.context()
    with tempfile.TemporaryDirectory() as tmp:
        docker = tools.public.Docker(Path(tmp))
        for key, changes in accepted().items():
            folder = out / key
            folder.mkdir()
            altered = revision.replace(files, changes)
            index = core._index(altered)
            core._write_snapshot(folder / "project", altered)
            full = core._read_snapshot(folder / "project", index)
            reports = tools.native(docker, row["contract"], full)
            record = dict(changes=changes, files=index, reports=reports)
            core._write_record(folder / "check.json", record)
            print(
                changes,
                [(r["version"], r["drc"]["error"], r["parity"]) for r in reports],
                flush=True,
            )


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("out", type=Path)
    a = p.parse_args()
    execute(a.source, a.out)
