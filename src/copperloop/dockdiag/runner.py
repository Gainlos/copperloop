"""Physical envelope and fixed-design diagnostic replay."""

import json
from pathlib import Path

from ..docking import contract
from ..revision import core
from ..transferlab.contract import need
from . import electrical, evidence, timing, transient


def arguments(cmd):
    sub = cmd.add_parser(
        "dockdiag", help="Review the dock path experiment and conditional timing bounds"
    ).add_subparsers(dest="action", required=True)
    for op in ("check", "report", "compare", "step", "clock"):
        p = sub.add_parser(op)
        p.add_argument("archive", type=Path)
        if op == "report":
            p.add_argument("--out", type=Path, required=True)
        elif op == "compare":
            p.add_argument("folder", type=Path)
            p.add_argument("simulation", type=Path)
        elif op == "step":
            p.add_argument("--source", type=int, choices=electrical.VOLT, default=3650)
            p.add_argument("--cable", type=int, choices=electrical.CABLE, default=550)
            p.add_argument("--temp", type=int, choices=electrical.TEMP, default=65)
            p.add_argument("--falling", action="store_true")
            p.add_argument("--pct", type=int, choices=electrical.FRACTION, default=50)
            p.add_argument("--delay", type=int, choices=electrical.DELAY, default=10)
        elif op == "clock":
            p.add_argument("--stable-us", type=int, default=2350)
            p.add_argument("--slower-percent", type=int, choices=range(0, 21), default=10)
            p.add_argument("--phases", type=int, default=1024)


def _numbers(row):
    return {k: v if type(v) in (int, bool) else round(float(v), 6) for k, v in row.items()}


def run(a):
    policy, data = evidence.load(a.archive)
    summary = data["summary"]
    if a.action == "compare":
        run = evidence.read_run(a.folder, policy)
        step = core._read_record(a.simulation)
        new = evidence.summarize(policy, run, step)
        return dict(
            environment=new["environment"],
            surge=new["surge"],
            same_summary=contract.pin(new) == contract.pin(summary),
            same_readings=contract.pin(step) == contract.pin(data["spice"]),
            adopted=False,
        )
    if a.action == "step":
        old, new = electrical.SWINGS[int(a.falling)]
        point = electrical.crossing(a.source, a.cable, a.temp, old, new, a.pct, a.delay)
        rows = transient.score(data["spice"]["measured"])
        (matched,) = [r for r in rows if all(r[k] == v for k, v in point.items())]
        return matched
    if a.action == "clock":
        need(0 <= a.stable_us <= 1000000, "settling")
        args = a.stable_us, (-a.slower_percent / 100, 0.1)
        return dict(
            assumptions=dict(stable_us=a.stable_us, slow_pct=a.slower_percent),
            bound=_numbers(timing.assess(*args)),
            sample=_numbers(timing.sweep(*args, a.phases)),
        )
    if a.action == "report":
        from .dashboard import render

        need(".." not in a.out.parts, "out path")
        core._fresh(a.out, (a.archive,))
        with a.out.open("x", encoding="utf-8") as sink:
            sink.write(render(data))
    return summary


def main(args):
    print(json.dumps(run(args), sort_keys=True, allow_nan=False))
    return 0
