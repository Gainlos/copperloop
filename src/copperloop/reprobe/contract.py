"""Scope and clock limits for replacement-instrument development orders."""

from ..blind.workorder import canonical, digest, parse
from ..transferlab import archive, electrical
from ..transferlab.contract import JOBS, need

ARMS = ("keep", "timing", "resistors", "fixed", "guarded", "joint")
PARTS = ("series_k", "shunt_k")
TIMING = ("wait_ns", "window_ns", "reads")
CLOCKS = {
    "pull": ((2, 23, 1), (5, 9, 2), (9, 16, 1), (1, 11, 2)),
    "cc": ((2, 56, 1), (8, 24, 2), (16, 42, 1), (16, 20, 2)),
}
STARTS = {
    "pull": ((2, 0), (2, 1), (8, 0), (8, 1), (24, 1)),
    "cc": ((2, 1), (8, 1), (24, 0), (24, 1), (48, 1)),
}
ERROR = 0.05
KICK = 0.002
COST = 10000000


def archive_data(folder):
    project = folder.parent / "v47"
    archive.load(project)
    return parse((project / "measurements.json").read_bytes())


def assignments(previous):
    return {job: previous["participants"][job]["channels"] for job in JOBS}


def orders(plans):
    table = {}
    for job in sorted(JOBS):
        kind = job.split("-")[1]
        active = int(job == "PWR10-cc")
        channels = [{k: c[k] for k in PARTS} for c in plans[job]]
        clocks = [[w * 1000, t * 1000, r] for w, t, r in CLOCKS[kind]]
        for i, (pf, first) in enumerate(STARTS[kind]):
            begin = dict(
                hold_pf=pf, ron_k=1, gap_ns=2000, **dict(zip(TIMING, clocks[first], strict=True))
            )
            table[f"{job}-{i}"] = dict(
                job=job, kind=kind, active=active, channels=channels, initial=begin, clocks=clocks
            )
    return table


def request(order, arm):
    need(type(arm) is str and arm in ARMS, "strategy")
    return {k: v for k, v in order.items() if k != "job"} | dict(
        max_error=ERROR, max_kick=KICK, budget=COST, mode=arm
    )


def applied(order, channels, schedule):
    i = order["active"]
    need(type(channels) is list and len(channels) == len(order["channels"]), "channel_count")
    for n, c in enumerate(channels):
        need(
            type(c) is dict
            and c.keys() == set(PARTS)
            and all(type(v) is int and v in electrical.GRID for v in c.values()),
            "part_grid",
        )
        need(n == i or c == order["channels"][n], "protected_channel")
    old = order["initial"]
    need(
        type(schedule) is dict
        and schedule.keys() == old.keys()
        and all(type(v) is int for v in schedule.values())
        and all(schedule[k] == old[k] for k in set(old) - set(TIMING))
        and [schedule[k] for k in TIMING] in order["clocks"],
        "clock_scope",
    )
    return (sum(channels[i][k] != order["channels"][i][k] for k in PARTS), schedule != old)


def plan(order, plans, channels, schedule):
    applied(order, channels, schedule)
    return [p | c for p, c in zip(plans[order["job"]], channels, strict=True)]


def label(job, channels):
    return job + "-" + digest(canonical(channels))[:16]


def fixture(order, schedule):
    return dict(job=order["job"], active=order["active"], schedule=schedule)


def flight(order, channels, schedule):
    return digest(canonical(dict(channels=channels, **fixture(order, schedule))))[:16]


def action(cost):
    count, clock = cost
    return ("joint" if clock else "resistors") if count else ("timing" if clock else "keep")


def good(record):
    return record["max_error"] <= ERROR and record["max_kick"] <= KICK
