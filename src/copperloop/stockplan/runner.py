"""Check the full factorial and inspect actual per-order actions."""

import json
from pathlib import Path

from ..blind.workorder import digest
from ..docking.contract import pin
from ..netwindow import runner as window
from ..revision import core
from ..stockaudit import runner as prior
from ..transferlab.contract import need
from . import study, verify

POLICY = "427ba6812de0f23178b96d94316280782c3fb4663ab1915187783c50884159eb"
LOCK = "fb67bff1c5cfc55e088aaad44bd36c355ac666d288a9411db476c43c43405e26"


def load(folder):
    policy = core._read_record(folder / "protocol.json")
    need(pin(policy) == POLICY and policy == study.identity(folder), "protocol")
    meta = core._read_record(folder / "study.json")
    need(
        pin(meta) == LOCK
        and meta["protocol"] == POLICY
        and meta["previous"] == prior.LOCK
        and meta["verifier"] == digest(Path(verify.__file__).read_bytes()),
        "study",
    )
    data = window.read(folder / "profile.json.gz", meta["profiles"])
    proof = window.read(folder / "direct.json.gz", meta["direct"])
    return meta, data, proof


def inspect(folder, repeat=False):
    meta, extra, proof = load(folder)
    base, profiles, past = prior.load(folder.parent / "v108")
    table = window.load(folder.parent / "v104")[1]
    if repeat:
        fresh = {arm: study.profile(arm) for arm in study.SELECTIONS}
        need(pin(fresh) == pin(extra), "evidence")
    combined = {**profiles, **extra}
    stats, rows = study.evaluate(table, combined)
    need(
        pin(stats) == pin(meta["stats"])
        and all(stats["stats"][k]["groups"] == v for k, v in base["summary"]["groups"].items()),
        "counts",
    )
    if repeat:
        need(pin(proof) == pin(verify.summary(table, combined, rows, past)), "verification")
    view = verify.display(table, stats, proof)
    need(pin(view) == meta["display"], "examples")
    return view


def arguments(cmd):
    sub = cmd.add_parser(
        "stockplan", help="Compare cost-sensitive stockroom programs and their complete traces"
    ).add_subparsers(dest="action", required=True)
    for name in ("check", "repeat", "inspect", "report"):
        p = sub.add_parser(name)
        p.add_argument("folder", type=Path)
        if name == "inspect":
            p.add_argument("index", type=int)
        if name == "report":
            p.add_argument("--out", type=Path, required=True)


def main(a):
    if a.action == "inspect":
        load(a.folder)
        table = window.load(a.folder.parent / "v104")[1]
        out = verify.example(a.index, study.inv.lookup(table))
    else:
        data = inspect(a.folder, a.action == "repeat")
        if a.action == "report":
            from .view import content

            core._fresh(a.out, (a.folder.parent,))
            need(".." not in a.out.parts, "destination")
            page = content(data)
            with a.out.open("x", encoding="utf-8") as f:
                f.write(page)
        out = dict(
            reran=a.action == "repeat",
            examples=len(data["examples"]),
            summary={name: row["outcomes"] for name, row in data["summary"].items()},
        )
    print(json.dumps(out, sort_keys=True, allow_nan=False))
    return 0
