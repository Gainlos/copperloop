"""Offline verification of stock-constrained diagnostics."""

import json
from pathlib import Path

from ..blind.workorder import digest, parse
from ..docking.contract import pin
from ..hubeco import runner as delivery
from ..revision import core
from ..transferlab.contract import need
from . import evidence, policy, referee

LOCK = "0d20a9cc87ca48ae6b0ea936e86ff60c54882e6afbfd0036ca08900ca8b11a9c"


def load(folder):
    study = core._read_record(folder / "study.json")
    need(pin(study) == LOCK and digest((folder / "PLAN.md").read_bytes()) == study["plan"], "study")
    for name, expected in study["code"].items():
        need(digest(Path(__file__).with_name(name).read_bytes()) == expected, "runtime")
    prior = delivery.load(folder.parent / "v81")["measured"]
    need(
        study["upstream"] == delivery.LOCK and study["native"] == pin(prior["submitted"]),
        "delivery",
    )
    return study, prior


def summary(study):
    cases = list(study["tasks"].values())
    return dict(
        orders=len(cases),
        projects=len(study["projects"]),
        designs=study["calibration"]["designs"],
        keep=sum(c["budget"] == 0 for c in cases),
        one=sum(c["budget"] == 1 for c in cases),
        two=sum(c["budget"] == 2 for c in cases),
        review=sum(c["budget"] is None for c in cases),
    )


def arguments(cmd):
    sub = cmd.add_parser(
        "servicebench", help="Check bounded stock edits on a measured hub"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "calibrate", "inspect", "grade", "compare"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action in ("inspect", "grade"):
            p.add_argument("order", choices=list(policy.SELECTED))
        if action == "grade":
            p.add_argument("proposal", help="JSON object with parts or review")
        if action == "compare":
            p.add_argument("projects", type=Path)


def main(args):
    study, prior = load(args.archive)
    if args.action == "inspect":
        result = study["tasks"][args.order]
    elif args.action == "grade":
        result = referee.grade(study["tasks"][args.order], parse(args.proposal))
    elif args.action == "calibrate":
        result = referee.calibrate()
        need(pin(result) == pin(study["calibration"]), "grid")
    else:
        tasks = referee.audit()
        need(pin(tasks) == pin(study["tasks"]), "vectors")
        if args.action == "compare":
            need(
                pin(evidence.seal(args.projects, prior, tasks)) == pin(study["projects"]),
                "projects",
            )
        result = summary(study)
    print(json.dumps(result, sort_keys=True, allow_nan=False))
    return 0
