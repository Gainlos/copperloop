"""Recheck selected pressure points, or inspect raw local ngspice traces."""

import gzip
import json
from pathlib import Path

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..revision import core
from ..transferlab.contract import need
from . import deck, guest, judge, measure, network

LOCK = "7367a9e350f57aaf074c186212ca35cd9cd91039cbdef077bbb1c2144b724ce8"


def code():
    return {
        m.__name__: digest(Path(m.__file__).read_bytes())
        for m in (deck, guest, judge, measure, network)
    }


def load(folder):
    meta = core._read_record(folder / "study.json")
    need(
        pin(meta) == LOCK
        and meta["code"] == code()
        and meta["plan"] == digest((folder / "PLAN.md").read_bytes()),
        "study",
    )
    path = folder / "envelopes.json.gz"
    need(not path.is_symlink() and path.stat().st_size < 3000000, "size")
    buf = path.read_bytes()
    need(digest(buf) == meta["payload"], "envelopes")
    data = parse(gzip.decompress(buf))
    need(meta["batches"] == [pin([r["hash"] for r in data])] * 2, "replication")
    cat = core._read_record(folder / "catalog.json")
    need(
        pin(cat) == meta["catalog"]
        and all(network.circuit(k) == v for k, v in cat["graphs"].items()),
        "parts",
    )
    return meta, data, cat


def verify(folder, primary=None, extension=None):
    meta, data, cat = load(folder)
    if primary is not None:
        need(core._read_record(primary / "errors.json") == {}, "batch")
        if extension is not None:
            need(core._read_record(extension / "errors.json") == {}, "followup")
        actual = measure.collect(primary, cat, extension)
        need(pin(actual) == pin(data), "recording")
    for row in data:
        judge.audit(row)
    result = judge.report(data)
    need(pin(result) == pin(meta["result"]), "score")
    return result


def arguments(cmd):
    sub = cmd.add_parser("surgelab", help="Audit reverse polarity and pulse stress").add_subparsers(
        dest="action", required=True
    )
    for action in ("summary", "check", "inspect", "raw"):
        p = sub.add_parser(action)
        p.add_argument("folder", type=Path)
        if action == "inspect":
            p.add_argument("id", type=int)
        if action == "raw":
            p.add_argument("primary", type=Path)
            p.add_argument("--extension", type=Path)


def main(a):
    if a.action in ("check", "raw"):
        value = verify(a.folder, getattr(a, "primary", None), getattr(a, "extension", None))
    else:
        meta, data, cat = load(a.folder)
        value = meta["result"]
        if a.action == "inspect":
            need(0 <= a.id < len(data), "case")
            row = data[a.id]
            value = dict(**row, failures=judge.grade(row), parts=cat["graphs"][row["case"][1]])
    print(json.dumps(value, sort_keys=True, allow_nan=False))
    return 0
