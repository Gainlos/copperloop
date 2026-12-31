"""Offline consistency checks for incomplete, concurrent studies."""

from collections import defaultdict, deque

from .audit import require
from .circuits import Circuits
from .coverage import coverage
from .gate20 import BUDGET, PROTOCOL, SHARED, design
from .matrix import schedule

STEPS = [dict(tool="inspect_window", args={"area": "both"}), dict(tool="propose_route", args={})]


def counts_valid(counts):
    return (
        isinstance(counts, list)
        and len(counts) == 2
        and all(type(x) is int and x >= 0 for x in counts)
        and counts[1] <= BUDGET["output_per_request"]
    )


def check_receipt(plan, receipt):
    require(
        receipt["protocol"] == PROTOCOL
        and receipt["cohort"] == "core4"
        and receipt["limits"] == BUDGET
        and receipt["eligible"] is True
        and receipt["probe_format"] == "maps_then_instruction"
        and receipt["task"] == "E14"
        and receipt["required"] == len(plan["models"]),
        "preflight protocol",
    )
    admitted = []
    for cfg, row in zip(plan["models"], receipt["results"], strict=True):
        require(all(row[k] == v for k, v in cfg.items()), "preflight model")
        require(row["error"] not in SHARED and type(row["passed"]) is bool, "preflight status")
        if not row["passed"]:
            require(bool(row["error"]), "preflight exclusion")
            continue
        require(
            row["error"] is None and row["steps"] == STEPS and len(row["responses"]) == 2,
            "preflight actions",
        )
        for response in row["responses"]:
            require(
                response["http"] == 200
                and response["stop"] == "end_turn"
                and counts_valid(response["reported"]),
                "preflight response",
            )
        admitted.append(cfg["model"])
    require(
        admitted and admitted == receipt["admitted"] and len(admitted) == receipt["passed"],
        "admitted models",
    )
    return admitted


def check_transport(row):
    if row["provider"] == "local":
        require("transport" not in row, "control transport")
        return
    logs, events = row["transport"], row["events"]
    failed = row["status"] == "runtime_error"
    require(len(events) <= len(logs) <= len(events) + int(failed), "transport length")
    for i, log in enumerate(logs):
        require(
            set(log) == {"model", "http", "stop", "reported"} and log["model"] == row["model"],
            "transport model",
        )
        counts = log["reported"]
        require(counts == [] or counts_valid(counts), "transport counts")
        if i < len(events):
            event = events[i]
            require(
                log["http"] == 200 and counts == [event["input_tokens"], event["output_tokens"]],
                "event transport",
            )
        elif log["http"] != 200:
            require(
                row["runtime"] == f"RedEDA request failed with HTTP {log['http']}",
                "provider error status",
            )
    if failed and row["runtime"].startswith("RedEDA request failed with HTTP "):
        require(len(logs) > len(events) and logs[-1]["http"] != 200, "missing HTTP failure")


def validate_lanes(data):
    """Replay starts (+index) and finishes (-index), then recover canonical rows."""
    plan = data["plan"]
    from . import open_study

    tasks = list(plan["tasks"])
    expected = (
        open_study.design(tasks, True) if plan["protocol"] == open_study.PROTOCOL else design(tasks)
    )
    require(plan == expected, "20k protocol")
    admitted = check_receipt(plan, data["admission"])
    require(data["coverage"] == coverage(plan, data["rows"]), "coverage")
    return validate_journal(data, admitted)


def validate_journal(data, admitted):
    """Check queue order, admission and stops independently of the metric version."""
    plan = data["plan"]
    items = dict(enumerate(schedule(plan), 1))
    queues = defaultdict(deque)
    for i, item in items.items():
        queues[item["model"]].append(i)
    starts = [j for j in data["journal"] if j > 0]
    records = dict(zip(sorted(starts), data["rows"], strict=True))
    require(len(records) == len(starts), "duplicate session")
    active = set()
    circuits = Circuits()
    controls = plan["controls"]
    for j in data["journal"]:
        require(type(j) is int and abs(j) in records, "session index")
        i = abs(j)
        item = items[i]
        model = item["model"]
        if j > 0:
            require(
                queues[model]
                and queues[model].popleft() == i
                and model not in active
                and not circuits.blocked(model),
                "lane order",
            )
            if model not in controls:
                require(
                    model in admitted and not any(queues[m] or m in active for m in controls),
                    "live dispatch",
                )
            active.add(model)
        else:
            require(model in active, "unexpected finish")
            active.remove(model)
            row = records[i]
            require(all(row[k] == v for k, v in item.items()), "scheduled identity")
            check_transport(row)
            circuits.observe(row)
    require(not active and not any(queues[m] for m in controls), "unfinished sessions")
    require(
        circuits.stopped == data["stopped"] and circuits.global_reason == data["global_reason"],
        "breaker history",
    )
    require(all(circuits.blocked(m) or not queues[m] for m in admitted), "unexplained omissions")
    return [items[i] for i in sorted(records)]
