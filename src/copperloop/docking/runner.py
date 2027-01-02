"""Review an offline public benchmark trial without loading the upstream exam."""

import json
from pathlib import Path

from ..revision import core
from ..transferlab.contract import need
from . import archive, contract


def arguments(cmd):
    sub = cmd.add_parser(
        "dock", help="Audit one public dock submission, its controls or a reproduction"
    ).add_subparsers(dest="action", required=True)
    for action in ("check", "report", "verify", "inspect", "compare"):
        p = sub.add_parser(action)
        p.add_argument("archive", type=Path)
        if action == "report":
            p.add_argument("--out", type=Path, required=True)
        if action in ("verify", "compare"):
            p.add_argument("input", type=Path)
        if action == "inspect":
            p.add_argument("--batch", type=int, choices=(1, 2), required=True)


def run(a):
    policy, data = archive.load(a.archive)
    if a.action == "verify":
        artifact = archive.project(a.input, policy)
        need(contract.pin(artifact) == contract.pin(data["readback"]), "readback")
        return dict(binding=policy["receipt"]["binding_sha256"], native=False, readback=artifact)
    if a.action == "compare":
        return archive.compare(a.input, policy, data)
    if a.action == "inspect":
        return data["records"][a.batch - 1]
    if a.action == "report":
        from .dashboard import render

        need(".." not in a.out.parts, "output")
        core._fresh(a.out, (a.archive,))
        with a.out.open("x", encoding="utf8") as f:
            f.write(render(policy, data))
    return data["aggregate"]


def main(args):
    print(json.dumps(run(args), sort_keys=True, allow_nan=False))
    return 0
