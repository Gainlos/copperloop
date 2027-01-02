"""Recheck distinct saved stockroom revisions once using both native engines."""

import argparse
import tempfile
from pathlib import Path

from ci import leverboard, leverlab
from copperloop.netdelivery import campaign as c

BASE = Path(__file__).resolve().parents[1] / "docs/evaluation"


def native(source, folders, out):
    spec = c.core._read_record(BASE / "v107/protocol.json")
    c.need(spec == c.protocol(BASE / "v107", spec["image"]), "binding")
    c.core._fresh(
        out, (BASE.parent, *folders, source, BASE.parents[1] / "src", BASE.parents[1] / "ci")
    )
    c.need(".." not in out.parts, "out")
    out.mkdir(parents=True)
    assembly = c.recover.source(BASE, source)
    row, _ = leverlab.context()
    with tempfile.TemporaryDirectory() as tmp:
        docker = leverlab.public.Docker(Path(tmp))
        for i, folder in enumerate(folders):
            for idx, arm in c.jobs():
                path = folder / f"{idx}-{arm}"
                record = c.core._read_record(path / "trial.json")
                c.need(
                    record["policy"] == c.pin(spec) and record["reverse"] == (i == 1), "protocol"
                )
                info = record["delivery"]
                if info is None:
                    continue
                files = c.core._read_snapshot(path / "project", info["files"])
                key = c.pin(info["files"])
                target = out / (key + ".json")
                if target.exists():
                    continue
                c.need(c.pin(info) == c.pin(c.recover.inspect(files, *assembly)), "structure")
                reports = leverboard.verify(docker, row, files)
                c.core._write_record(target, dict(files=info["files"], reports=reports))
                print(
                    key[:12],
                    [(r["version"], r["opens"], r["parity"], len(r["errors"])) for r in reports],
                    flush=True,
                )


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("source", type=Path)
    cli.add_argument("folders", nargs=2, type=Path)
    cli.add_argument("out", type=Path)
    args = cli.parse_args()
    native(args.source, args.folders, args.out)
