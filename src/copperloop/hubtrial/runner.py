"""Verify the frozen hub study."""

import json
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..hubeco import runner as design
from ..revision import core
from ..transferlab.contract import need
from . import audit, safeguard

POLICY = "c045d6796596c7464d00f70149d0adaed28e7243c8054163bd5f7a1612db86fc"
ARCHIVE = "497bee9a1a72ea7c63ba944cf90c5d5edc1220a500425fa2516ea1bc5496b349"


def inputs(folder):
    protocol = core._read_record(folder / "protocol.json")
    need(
        pin(protocol) == POLICY and digest((folder / "PLAN.md").read_bytes()) == protocol["plan"],
        "protocol",
    )
    need(
        protocol["code"]["safeguard.py"] == digest(Path(safeguard.__file__).read_bytes()),
        "supplement",
    )
    parent = folder.parent / "v81"
    doc = design.load(parent)
    check = design.audit(parent, doc)
    need(
        check["tracked"] == protocol["delivery"] and protocol["prior"] == design.LOCK, "production"
    )
    return protocol, doc


def import_rows(path):
    need(not path.is_symlink() and path.is_dir() and len(list(path.iterdir())) == 6, "batches")
    return {
        f"{n}-{arm}": core._read_record(path / f"{n}-{arm}.json")
        for n in (1, 2)
        for arm in audit.ARMS
    }


def load(folder):
    protocol, doc = inputs(folder)
    trials = core._read_record(folder / "observed.json")
    need(pin(trials) == ARCHIVE, "result archive")
    return protocol, trials, audit.summarize(protocol, trials), doc


def arguments(cmd):
    sub = cmd.add_parser("hubtrial", help="Compare fixed public DW-HUB submissions").add_subparsers(
        dest="action", required=True
    )
    for action in ("check", "report", "compare"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action == "compare":
            p.add_argument("runs", type=Path)
        if action == "report":
            p.add_argument("--out", type=Path, required=True)
            p.add_argument("--project", type=Path)


def main(args):
    protocol, trials, summary, doc = load(args.archive)
    if args.action == "compare":
        second = audit.summarize(protocol, import_rows(args.runs))
        summary = dict(observed=second, outcomes_match=pin(second) == pin(summary), adopted=False)
    if args.action == "report":
        from .view import content

        protected = [args.archive.parent]
        files = None
        if args.project:
            protected.append(args.project)
            files = core._read_snapshot(args.project, doc["measured"]["summary"]["files"])
        need(".." not in args.out.parts, "output")
        core._fresh(args.out, protected)
        data = content(args.archive, protocol, trials, summary, doc, files)
        with args.out.open("x", encoding="utf-8") as fh:
            fh.write(data)
    print(json.dumps(summary, sort_keys=True, allow_nan=False))
    return 0
