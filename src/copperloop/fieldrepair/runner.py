"""Inspect and replay small, fixed service campaigns on two saved projects."""

import asyncio
import gzip
import json
from collections import Counter
from pathlib import Path

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..revision import core
from ..transferlab.contract import need
from . import audit, batch, explain, service

POLICY = "0a696dc81ebe18c4c9261fa0cb45d92f39d3fd349c547e835e6ff8798c44b00f"
LOCK = "9d7cf435f036bfdc4f4b1dbc78d56ffa9c70cb5539120e902830c1f78d520487"


def protocol(folder):
    p = core._read_record(folder / "protocol.json")
    need(
        pin(p) == POLICY
        and p["prior"] == batch.previous.LOCK
        and p["program"] == batch.identity()
        and p["driver"] == digest(Path(batch.__file__).read_bytes())
        and p["plan"] == digest((folder / "PLAN.md").read_bytes()),
        "protocol",
    )
    return p


def load(folder):
    p = protocol(folder)
    record = core._read_record(folder / "study.json")
    need(
        pin(record) == LOCK
        and record["policy"] == POLICY
        and record["auditor"] == digest(Path(audit.__file__).read_bytes()),
        "study",
    )
    path = folder / "sessions.json.gz"
    need(not path.is_symlink() and path.stat().st_size < 1000000, "size")
    raw = path.read_bytes()
    need(digest(raw) == record["payload"], "payload")
    return p, record, parse(gzip.decompress(raw))


def verify(spec, logs, base, receipts):
    _, past = batch.previous.load(base / "v101")
    report = audit.outcomes(spec, logs, past)
    need(sorted(receipts) == report["projects"], "native scope")
    for row in [
        *spec["inputs"].values(),
        *[s["delivery"] for group in logs for s in group.values() if s["delivery"]],
    ]:
        card = receipts[pin(row["files"])]
        need(row["files"] == card["files"], "handoff")
        batch.projects.verify_native(base, row["case"], card["reports"])
    return report


def check(folder):
    p, m, s = load(folder)
    report = verify(p, s, folder.parent, m["native"])
    need(pin(report) == pin(m["result"]), "replay")
    return report


def summary(out):
    return dict(
        paired=out["repeated"],
        calls=out["calls"],
        native_versions=len(out["projects"]),
        reran_native=False,
        batches=[
            {
                a: dict(Counter(v["status"] for k, v in report.items() if k.endswith("-" + a)))
                for a in service.METHODS
            }
            for report in out["reports"]
        ],
    )


def arguments(cmd):
    sub = cmd.add_parser(
        "fieldrepair", help="Trace measured revisions to the actual saved projects"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "inspect", "report", "prepare", "run", "compare"):
        p = sub.add_parser(action)
        p.add_argument("folder", type=Path)
        if action == "inspect":
            p.add_argument("key", choices=service.KEYS)
        if action == "report":
            p.add_argument("--out", type=Path, required=True)
        if action in ("prepare", "run", "compare"):
            for name in ("lever", "dock", "inputs"):
                p.add_argument(name, type=Path)
        if action == "run":
            p.add_argument("out", type=Path)
            p.add_argument("--reverse", action="store_true")
        if action == "compare":
            for name in ("first", "second", "native"):
                p.add_argument(name, type=Path)


def operate(a):
    p = protocol(a.folder)
    protected = (a.lever, a.dock, a.folder.parent)
    src = batch.projects.sources(a.folder.parent, a.lever, a.dock)
    if a.action == "prepare":
        core._fresh(a.inputs, protected)
        need(".." not in a.inputs.parts, "destination")
        fresh = batch.prepare(a.folder, a.inputs, src, p["image"])
        need(pin(fresh) == POLICY, "input")
        return dict(protocol=POLICY)
    if a.action == "run":
        core._fresh(a.out, (*protected, a.inputs))
        need(".." not in a.out.parts, "destination")
        asyncio.run(batch.run(p, src, a.inputs, a.out, a.reverse))
        return dict(reverse=a.reverse)
    logs, inputs = audit.capture(p, src, a.inputs, [a.first, a.second])
    receipts = audit.native(a.native, inputs, a.folder.parent)
    report = verify(p, logs, a.folder.parent, receipts)
    _, meta, _ = load(a.folder)
    return dict(
        runs=summary(report),
        matches=pin(report) == pin(meta["result"]) and pin(receipts) == pin(meta["native"]),
        adopted=False,
    )


def main(a):
    if a.action in ("prepare", "run", "compare"):
        out = operate(a)
    elif a.action == "check":
        out = summary(check(a.folder))
    else:
        p, record, sessions = load(a.folder)
        examples = explain.examples(p, sessions, record["result"])
        if a.action == "inspect":
            out = next(c for c in examples if c["key"] == a.key)
        else:
            from .view import content

            core._fresh(a.out, (a.folder.parent,))
            need(".." not in a.out.parts, "destination")
            page = content(examples)
            with a.out.open("x", encoding="utf-8") as f:
                f.write(page)
            out = summary(record["result"])
    print(json.dumps(out, sort_keys=True, allow_nan=False))
    return 0
