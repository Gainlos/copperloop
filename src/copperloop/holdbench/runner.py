"""Read deadline evidence or recompute each complete period from a local batch."""

import gzip
import json
from pathlib import Path

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..lampbench import runner as previous
from ..revision import core
from ..transferlab.contract import need
from . import events, judge, schedule

LOCK = "e57a2ea47eb5153e2d812c25fea05f4f5b8181391494d7592d3974dbaea503f1"


def code():
    return {k.__name__: digest(Path(k.__file__).read_bytes()) for k in (schedule, events, judge)}


def load(folder):
    meta = core._read_record(folder / "study.json")
    need(
        pin(meta) == LOCK
        and meta["plan"] == digest((folder / "PLAN.md").read_bytes())
        and meta["code"] == code()
        and meta["parent"] == previous.LOCK,
        "study",
    )
    path = folder / "periods.json.gz"
    need(not path.is_symlink() and path.stat().st_size < 3_000_000, "size")
    buf = path.read_bytes()
    need(digest(buf) == meta["payload"], "periods")
    data = parse(gzip.decompress(buf))
    need(meta["batches"] == [pin([r["source"] for r in data])] * 2, "batches")
    return meta, data


def verify(folder, raw=None):
    meta, data = load(folder)
    previous.load(folder.parent / "v93")
    graph = previous.lamp.load(folder.parent / "v92")[0]["circuits"]["joint"]
    if raw is not None:
        need(core._read_record(raw / "errors.json") == {}, "native failure")
    for i, row in enumerate(data):
        need(row["circuit"] == digest(schedule.netlist(graph, row["case"])), "circuit")
        if raw is not None:
            need(pin(events.measure(raw, graph, i)) == pin(row), "recording")
    result = judge.summarize(data)
    need(pin(result) == pin(meta["result"]), "measurement")
    return result


def arguments(cmd):
    sub = cmd.add_parser(
        "holdbench", help="Inspect 10 ms contact gates and 20 ms relay response"
    ).add_subparsers(dest="action", required=True)
    for action in ("summary", "report", "check", "inspect", "raw"):
        p = sub.add_parser(action)
        p.add_argument("folder", type=Path)
        if action == "inspect":
            p.add_argument("index", type=int)
        if action == "raw":
            p.add_argument("batch", type=Path)
        if action == "report":
            p.add_argument("--out", type=Path, required=True)


def main(a):
    if a.action in ("check", "raw"):
        result = verify(a.folder, getattr(a, "batch", None))
    else:
        meta, data = load(a.folder)
        result = meta["result"]
        if a.action == "inspect":
            need(0 <= a.index < len(data), "case")
            result = judge.verdict(data[a.index])
        if a.action == "report":
            from .view import render

            need(".." not in a.out.parts, "path")
            core._fresh(a.out, (a.folder.parent,))
            with a.out.open("x", encoding="utf8") as f:
                f.write(render(data, result))
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0
