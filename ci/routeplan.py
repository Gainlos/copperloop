"""Build routed handoffs for example orders, then re-run both native inspectors."""

import argparse
import tempfile
from pathlib import Path

from ci import leverboard, leverlab
from copperloop.docking.contract import pin
from copperloop.netboard import recover
from copperloop.netsearch import instrument
from copperloop.revision import core
from copperloop.routeplan import client
from copperloop.transferlab.contract import need

BASE = Path(__file__).resolve().parents[1] / "docs/evaluation"


def produce(source, prices, ids, out):
    core._fresh(out, (source, BASE.parent, BASE.parents[1] / "src", BASE.parents[1] / "ci"))
    need(".." not in out.parts, "target")
    assembly = recover.source(BASE, source)
    row, _ = leverlab.context()
    out.mkdir(parents=True)
    links = {}
    with tempfile.TemporaryDirectory() as tmp:
        docker = leverlab.public.Docker(Path(tmp))
        for i in ids:
            for arm in client.ARMS:
                decision = client.execute(instrument.inv.spec(i), arm, prices, instrument.measure)
                key = f"{i}/{arm}"
                if "design" not in decision:
                    links[key] = None
                    continue
                files = recover.build.generate(*assembly, decision["design"], decision["topology"])
                mapping = core._index(files)
                value = pin(mapping)
                links[key] = value
                target = out / value
                if target.exists():
                    continue
                core._write_snapshot(target / "project", files)
                saved = core._read_snapshot(target / "project", mapping)
                metrics = recover.inspect(saved, *assembly)
                reports = leverboard.verify(docker, row, saved)
                core._write_record(target / "native.json", dict(check=metrics, reports=reports))
                print(
                    key,
                    value[:10],
                    [(k["version"], k["parity"], k["opens"], len(k["errors"])) for k in reports],
                    flush=True,
                )
    core._write_record(out / "links.json", links)


if __name__ == "__main__":
    from copperloop.coppercost import runner as costs
    from copperloop.routeplan import runner, study

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("source", type=Path)
    p.add_argument("out", type=Path)
    args = p.parse_args()
    prices = study.costmap(costs.load(BASE / "v110")[0]["results"])
    produce(args.source, prices, runner.load(BASE / "v111")[0]["results"]["examples"], args.out)
