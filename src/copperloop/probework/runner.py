"""Validate isolated instrument sessions and native project receipts."""

import asyncio
import gzip
import json
from pathlib import Path

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..revision import core
from ..stresstest import runner as prior
from ..transferlab.contract import need
from . import audit, experiment, projects, transport

POLICY = "fe09094aab1ecf2bc6a7764b6ef9833c3445ef954037f0d9bc7675f931865817"
LOCK = "7988700f898e27117d0851511066f986ffb999bcdc8388272c169bea93a89bf0"


def protocol(folder):
    spec = core._read_record(folder / "protocol.json")
    need(
        pin(spec) == POLICY
        and spec["prior"] == prior.LOCK
        and spec["plan"] == digest((folder / "PLAN.md").read_bytes()),
        "fixed experiment",
    )
    need(
        spec["program"] == transport.identity()
        and spec["code"]
        == {m.__name__: digest(Path(m.__file__).read_bytes()) for m in (projects, transport)},
        "client",
    )
    return spec


def code():
    return {m.__name__: digest(Path(m.__file__).read_bytes()) for m in (audit, experiment)}


def load(folder):
    spec = protocol(folder)
    study = core._read_record(folder / "study.json")
    need(pin(study) == LOCK and study["code"] == code() and study["protocol"] == POLICY, "study")
    path = folder / "sessions.json.gz"
    need(not path.is_symlink() and path.stat().st_size < 4000000, "archive size")
    raw = path.read_bytes()
    need(digest(raw) == study["payload"], "payload")
    return spec, study, parse(gzip.decompress(raw))


def check(folder):
    spec, meta, runs = load(folder)
    audit.verify_native(meta["native"], spec["inputs"], folder.parent)
    actual = audit.assess(spec, runs, prior.load(folder.parent / "v99")[1])
    need(pin(actual) == pin(meta["result"]), "result")
    return actual


def summary(result):
    counts = {k: v for k, v in result.items() if k != "batches"}
    return dict(
        **counts,
        alerts=[
            {
                key: dict(missed=r.get("missed"), escaped=r.get("escaped"), status=r["status"])
                for key, r in batch.items()
                if r.get("missed") or r.get("false_alarm") or r["status"] != "complete"
            }
            for batch in result["batches"]
        ],
        native_rerun=False,
    )


def arguments(cmd):
    sub = cmd.add_parser(
        "probework", help="Replay isolated measurement plans on saved hardware development files"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "inspect", "run", "compare"):
        p = sub.add_parser(action)
        p.add_argument("folder", type=Path)
        if action == "inspect":
            p.add_argument("key", choices=projects.KEYS)
            p.add_argument("method", choices=transport.client.ARMS)
            p.add_argument("--batch", type=int, choices=(1, 2), default=1)
        if action == "run":
            for k in ("boards", "lever", "dock", "out"):
                p.add_argument(k, type=Path)
            p.add_argument("--reverse", action="store_true")
        if action == "compare":
            for k in ("first", "second", "native"):
                p.add_argument(k, type=Path)


def main(a):
    spec = protocol(a.folder)
    if a.action == "run":
        asyncio.run(
            experiment.execute(
                a.folder, a.folder.parent, a.boards, a.lever, a.dock, a.out, a.reverse
            )
        )
        return 0
    if a.action == "check":
        result = summary(check(a.folder))
    else:
        _, meta, sessions = load(a.folder)
        if a.action == "inspect":
            name = a.key + "-" + a.method
            result = dict(
                case=spec["inputs"][a.key]["case"],
                session=sessions[a.batch - 1][name],
                grade=meta["result"]["batches"][a.batch - 1][name],
            )
        else:
            runs = [
                audit.batch(path, spec, rev) for path, rev in ((a.first, False), (a.second, True))
            ]
            reports = audit.native(a.native, spec["inputs"], a.folder.parent)
            graded = audit.assess(spec, runs, prior.load(a.folder.parent / "v99")[1])
            result = dict(
                current=summary(graded),
                matches=pin(graded) == pin(meta["result"]) and pin(reports) == pin(meta["native"]),
                adopted=False,
            )
    print(json.dumps(result, allow_nan=False, sort_keys=True))
    return 0
