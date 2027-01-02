"""Offline archive, full instrument replay and per-requirement witnesses."""

import gzip
import hashlib
import json
import tempfile
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..leverlab import runner as lever
from ..revision import core
from ..servicebench import runner as hub
from ..transferlab.contract import need
from . import audit
from . import study as s

LOCK = "bbc154416d0a599ac5829cf1dd138cf1e14ca34d84a51820bb9fbb295c1af455"


def protocol(folder):
    record = {
        k: digest(Path(v.__file__).read_bytes())
        for k, v in vars(s).items()
        if k in ("client", "meter", "hub", "referee", "check", "lever")
    }
    record.update(
        driver=digest(Path(s.__file__).read_bytes()), plan=digest((folder / "PLAN.md").read_bytes())
    )
    return record


def uncompressed(path):
    h = hashlib.sha256()
    with gzip.open(path, "rb") as f:
        while chunk := f.read(2**20):
            h.update(chunk)
    return h.hexdigest()


def load(folder):
    record = core._read_record(folder / "study.json")
    need(
        pin(record) == LOCK
        and protocol(folder) == record["protocol"]
        and record["audit"] == digest(Path(audit.__file__).read_bytes()),
        "archive",
    )
    need(
        record["parents"] == [lever.LOCK, hub.LOCK] and record["batches"] == [record["source"]] * 2,
        "repeat",
    )
    path = folder / "trials.jsonl.gz"
    need(not path.is_symlink() and path.stat().st_size < 12000000, "payload")
    blob = path.read_bytes()
    need(digest(blob) == record["payload"], "payload")
    return record, blob


def verify(folder, repeat=False):
    record, blob = load(folder)
    lever.load(folder.parent / "v88")
    hub.load(folder.parent / "v85")
    data = audit.summarize_all(blob)
    need(
        pin(data) == pin(record["results"])
        and uncompressed(folder / "trials.jsonl.gz") == record["source"],
        "summary",
    )
    if repeat:
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "trials.jsonl.gz"
            s.payload(out)
            need(uncompressed(out) == record["source"], "raw")
    return summary(data)


def summary(data):
    return {
        k: dict(
            designs=v["designs"],
            arms={
                arm: {
                    b: {key: m[key] for key in ("released", "escaped", "missed", "false_alarm")}
                    for b, m in observations.items()
                }
                for arm, observations in v["arms"].items()
            },
        )
        for k, v in data.items()
    }


def inspect(blob, name):
    row = next((v for v in audit.records(blob) if v["case"][1] == name), None)
    need(row is not None, "unknown design")
    return audit.inspect(row)


def arguments(cmd):
    sub = cmd.add_parser(
        "stresstest", help="Compare active self-tests with complete endpoint grades"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "repeat", "summary", "inspect", "report"):
        p = sub.add_parser(action)
        p.add_argument("folder", type=Path)
        if action == "report":
            p.add_argument("--out", type=Path, required=True)
        if action == "inspect":
            p.add_argument("design")


def main(a):
    if a.action in ("check", "repeat"):
        output = verify(a.folder, a.action == "repeat")
    else:
        record, blob = load(a.folder)
        output = inspect(blob, a.design) if a.action == "inspect" else summary(record["results"])
    if a.action == "report":
        from .view import content

        need(".." not in a.out.parts, "output")
        core._fresh(a.out, (a.folder.parent,))
        examples = [inspect(blob, k) for k in ("L168", "B03.022", "B01.407", "B04.153")]
        page = content(record["results"], examples)
        with a.out.open("x", encoding="utf-8") as f:
            f.write(page)
    print(json.dumps(output, sort_keys=True, allow_nan=False))
    return 0
