"""Host-side reinspection of a fixed product without invoking a model or a shell."""

import json
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..hub import runner as previous
from ..revision import core
from ..transferlab.contract import need
from . import verify, window

LOCK = "75a08cac4a7af5118190b9554d59723dbebc4a31614cc6b6f423f0d174e89f68"


def load(folder):
    doc = core._read_record(folder / "checks.json")
    need(pin(doc) == LOCK and doc["plan"] == digest((folder / "PLAN.md").read_bytes()), "release")
    need(
        doc["prior"] == previous.LOCK and doc["replays"] == [pin(doc["measured"])] * 2, "provenance"
    )
    for file, sha in doc["package"].items():
        need(sha == digest(Path(__file__).with_name(file).read_bytes()), "code")
    return doc


def audit(folder, doc):
    initial = previous.load(folder.parent / "v80")["current"]["batch"]
    prior = initial["report"]["results"]["original"]
    record = doc["measured"]
    result = verify.reconcile(
        record["summary"], record["base"], record["submitted"], record["controller"], prior
    )
    need(doc["draft"][0]["drc"]["error"] == {"courtyards_overlap": 6}, "failed first layout")
    need(doc["window"] == window.envelope(), "corner drift")
    return dict(
        **result, controls=len(doc["controls"]), corners=doc["window"]["corners"], upstream=False
    )


def arguments(cmd):
    sub = cmd.add_parser("hubeco", help="Audit the public eight-layer dock upgrade").add_subparsers(
        dest="action", required=True
    )
    for action in ("check", "compare", "project", "window"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action in ("project", "compare"):
            p.add_argument("path", type=Path)


def main(args):
    doc = load(args.archive)
    summary = audit(args.archive, doc)
    if args.action == "compare":
        need(pin(core._read_record(args.path)) == doc["replays"][0], "replay differs")
        summary.update(identical=True)
    if args.action == "project":
        files = core._read_snapshot(args.path, doc["measured"]["summary"]["files"])
        summary.update(files=len(files))
    if args.action == "window":
        summary = doc["window"]
    print(json.dumps(summary, sort_keys=True))
    return 0
