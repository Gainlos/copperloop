"""Locked switching observations and post-hoc timing sensitivity."""

import gzip
import json
from pathlib import Path

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..leverboard import runner as lever
from ..lightlab import runner as lamp
from ..revision import core
from ..transferlab.contract import need
from . import deck, judge, observe, stress

LOCK = "952646c60ae111f06d91186dfc3c9f271292970df3c7de403164dad37d324453"


def code():
    return {
        m.__name__: digest(Path(m.__file__).read_bytes()) for m in (deck, judge, observe, stress)
    }


def report(data, graph):
    return dict(short=judge.report(data), lag=stress.summarize(stress.audit(graph)))


def load(folder):
    meta = core._read_record(folder / "study.json")
    need(
        pin(meta) == LOCK
        and meta["code"] == code()
        and meta["plan"] == digest((folder / "PLAN.md").read_bytes()),
        "study",
    )
    need(meta["light"] == lamp.LOCK and meta["lever"] == lever.LOCK, "parents")
    path = folder / "cycles.json.gz"
    need(path.is_file() and not path.is_symlink() and path.stat().st_size < 500000, "size")
    buf = path.read_bytes()
    need(digest(buf) == meta["payload"], "cycles")
    data = parse(gzip.decompress(buf))
    need(
        meta["batches"] == [pin([r["hash"] for r in data])] * 2
        and meta["pilot"] == [pin([r["hash"] for r in data[:34]])] * 2,
        "batches",
    )
    return meta, data


def verify(folder, raw=None):
    meta, data = load(folder)
    lever.load(folder.parent / "v89")
    graphs = lamp.load(folder.parent / "v92")[0]["circuits"]
    for case in data:
        args = case["args"]
        need(case["deck"] == digest(deck.netlist(graphs[args[0]], args)), "deck")
    if raw is not None:
        need(
            core._read_record(raw / "errors.json") == {}
            and pin(observe.measure(raw, graphs)) == pin(data),
            "raw",
        )
    result = report(data, graphs["joint"])
    need(pin(result) == pin(meta["result"]), "replay")
    return result


def arguments(cmd):
    sub = cmd.add_parser(
        "lampbench", help="Inspect or rescore stored switching cycles"
    ).add_subparsers(dest="action", required=True)
    for action in ("summary", "check", "inspect", "raw"):
        p = sub.add_parser(action)
        p.add_argument("folder", type=Path)
        if action == "inspect":
            p.add_argument("id", type=int)
        if action == "raw":
            p.add_argument("source", type=Path)


def main(a):
    if a.action in ("check", "raw"):
        result = verify(a.folder, getattr(a, "source", None))
    else:
        meta, data = load(a.folder)
        result = meta["result"]
        if a.action == "inspect":
            need(0 <= a.id < len(data), "case")
            result = judge.analyze(data[a.id])
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0
