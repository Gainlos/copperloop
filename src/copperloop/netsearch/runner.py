"""Inspect restricted inventories and compare terminal choices at fixed budgets."""

import gzip
import json
from pathlib import Path

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..netwindow import runner as reference
from ..revision import core
from ..transferlab.contract import need
from . import grade, trials
from . import inventory as inv

LOCK = "dcb2db9d5b3e6b56f526e3f7861dfa1747aeefad02e9d839ee7c4f2cc295bb89"
POLICY = "af99b62a0693d9140782fce2de1e939b0ec6b4ba83d98a4f4e63ae092fe1ea24"


def code():
    return {m.__name__: digest(Path(m.__file__).read_bytes()) for m in (grade, trials)}


def load(folder):
    protocol = core._read_record(folder / "protocol.json")
    need(pin(protocol) == POLICY and protocol == trials.identity(folder), "protocol")
    meta = core._read_record(folder / "study.json")
    need(
        pin(meta) == LOCK
        and meta["policy"] == POLICY
        and meta["previous"] == reference.LOCK
        and meta["code"] == code(),
        "study",
    )
    path = folder / "sessions.json.gz"
    need(not path.is_symlink() and path.stat().st_size < 1500000, "path")
    buf = path.read_bytes()
    need(digest(buf) == meta["payload"], "payload")
    raw = gzip.decompress(buf)
    need(meta["replicas"] == [digest(raw)] * 2, "replication")
    return meta, parse(raw)


def check(folder, repeat=False):
    meta, data = load(folder)
    table = reference.load(folder.parent / "v104")[1]
    actual = grade.report(data, table, repeat)
    need(pin(actual) == pin(meta["summary"]), "result")
    return dict(
        orders=actual["census"]["sample"]["groups"],
        trials=actual["run_count"],
        replayed=repeat,
        outcomes={arm: v["all"]["outcomes"] for arm, v in actual["summary"].items()},
    )


def arguments(cmd):
    sub = cmd.add_parser(
        "netsearch", help="Measure when restricted stock requires new wiring"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "repeat", "inspect", "inventory"):
        p = sub.add_parser(name)
        p.add_argument("folder", type=Path)
        if name in ("inspect", "inventory"):
            p.add_argument("index", type=int)
        if name == "inspect":
            p.add_argument("arm", choices=inv.ARMS)


def main(a):
    if a.action in ("check", "repeat"):
        result = check(a.folder, a.action == "repeat")
    else:
        _, data = load(a.folder)
        table = reference.load(a.folder.parent / "v104")[1]
        if a.action == "inspect":
            result = grade.explain(data, table, a.index, a.arm)
        else:
            result = dict(
                stock=inv.decode(a.index),
                sampled=a.index in inv.selected(),
                solutions_at_most=inv.brute(a.index, inv.lookup(table)),
            )
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0
