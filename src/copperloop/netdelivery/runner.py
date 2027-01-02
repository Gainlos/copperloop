"""Re-audit a sealed campaign or execute a disjoint repeat."""

import asyncio
import gzip
import json
from pathlib import Path

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..netsearch import runner as prior
from ..revision import core
from ..transferlab.contract import need
from . import audit
from . import campaign as c

POLICY = "582160c66551ac9931d17b2c85778a3e7752ccb6597fc4079efaf7081c679acd"
LOCK = "9bbb76ae854f1ef188fc17751fe032a4b071d50f79c5207a5609f767484745dc"


def policy(folder):
    p = core._read_record(folder / "protocol.json")
    need(pin(p) == POLICY and p == c.protocol(folder, p["image"]), "policy")
    return p


def load(folder):
    p = policy(folder)
    meta = core._read_record(folder / "study.json")
    need(
        pin(meta) == LOCK
        and meta["protocol"] == POLICY
        and meta["reference"] == prior.LOCK
        and meta["audit"] == digest(Path(audit.__file__).read_bytes()),
        "study",
    )
    path = folder / "sessions.json.gz"
    need(not path.is_symlink() and path.stat().st_size <= 1000000, "path")
    buf = path.read_bytes()
    need(digest(buf) == meta["payload"], "payload")
    return p, meta, parse(gzip.decompress(buf))


def check(folder):
    p, meta, data = load(folder)
    _, past = prior.load(folder.parent / "v106")
    results = audit.grade(p, data, meta["receipts"], past)
    need(pin(results) == pin(meta["results"]), "results")
    return results


def arguments(cmd):
    sub = cmd.add_parser(
        "netdelivery", help="Replay isolated stock selection and project verification"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "inspect", "run", "compare"):
        p = sub.add_parser(name)
        p.add_argument("folder", type=Path)
        if name == "inspect":
            p.add_argument("index", type=int, choices=c.inv.selected()[:8])
            p.add_argument("arm", choices=c.inv.ARMS)
        if name in ("run", "compare"):
            p.add_argument("source", type=Path)
        if name == "run":
            p.add_argument("out", type=Path)
            p.add_argument("--reverse", action="store_true")
        if name == "compare":
            p.add_argument("first", type=Path)
            p.add_argument("second", type=Path)
            p.add_argument("receipts", type=Path)


def main(a):
    spec, record, data = load(a.folder)
    if a.action == "check":
        out = dict(**check(a.folder), reran_native=False)
    elif a.action == "inspect":
        out = [group[f"{a.index}-{a.arm}"] for group in data]
    else:
        assembly = c.recover.source(a.folder.parent, a.source)
        if a.action == "run":
            core._fresh(a.out, (a.folder.parent, a.source))
            need(".." not in a.out.parts, "target")
            asyncio.run(c.run(spec, assembly, a.out, a.reverse))
            out = dict(reverse=a.reverse)
        else:
            _, past = prior.load(a.folder.parent / "v106")
            groups = audit.capture(spec, (a.first, a.second), assembly)
            native = audit.receipts(a.receipts)
            results = audit.grade(spec, groups, native, past)
            out = dict(
                **results,
                matches=pin(results) == pin(record["results"])
                and pin(native) == pin(record["receipts"]),
                adopted=False,
            )
    print(json.dumps(out, sort_keys=True, allow_nan=False))
    return 0
