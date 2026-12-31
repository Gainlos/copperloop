"""Verify the frozen v1 comparison from actions. Only native replay trusts fresh measurements."""

import json
from math import isfinite
from pathlib import Path

from jsonschema import Draft202012Validator
from shapely import LineString, box

from . import comparison, inputs, open_map, pairs
from .audit import require, verify_grade
from .board import Route, bend_count
from .gate20 import BUDGET
from .lane_audit import check_receipt, validate_journal
from .open_study import input_hashes
from .registry import registry
from .session import compact, feedback


def check_grade(attempt, args, spec):
    verify_grade(attempt, spec)
    path = Route(**args).path(spec["ends"])
    line = LineString(path)
    invalid = len(set(map(tuple, path))) != len(path) or not box(*spec["window"]).covers(line)
    require(invalid == (attempt["outcome"] == "invalid"), "submission envelope")
    if invalid:
        return
    gates = attempt["checks"]
    require(gates["locked"] and gates["reference"], "trusted rewrite")
    if gates["chain"]:
        require(attempt["points"] == path, "submitted points")
        require(gates["spec"] and gates["window"], "generated segment properties")
        require({"route_length", "angles"} <= gates.keys(), "missing gate")
        if attempt["metrics"]:
            metrics = attempt["metrics"]
            require(
                metrics["length_mm"] == round(line.length, 6)
                and metrics["bends"] == bend_count(path),
                "route shape",
            )
    else:
        require(not attempt["points"] and attempt["metrics"] is None, "unmeasurable chain")


def validate_row(row, view, spec):
    local = row["provider"] == "local"
    mode, arm = row["regime"], row["arm"]
    window = inputs.Window(view, mode, arm == "hybrid")
    events, trials = row["events"], row["attempts"]
    require(len(events) <= BUDGET["actions"], "action count")
    require(
        type(row["elapsed_s"]) in (int, float)
        and isfinite(row["elapsed_s"])
        and row["elapsed_s"] >= 0,
        "elapsed",
    )
    n = used = 0
    passed = False
    for event in events:
        require(
            not passed
            and n < (1 if local else BUDGET["submissions"])
            and used < BUDGET["reported_tokens"],
            "event after stop",
        )
        for key in ("input_tokens", "output_tokens"):
            value = event[key]
            require(type(value) is int and value >= 0 and (not local or not value), "usage")
            used += value
        tool, args = event["tool"], event["args"]
        require(inputs.parse(compact(dict(tool=tool, **args))) == (tool, args), "action syntax")
        if local:
            expected = inputs.control(arm, mode, view["brief"], window.latest)
            require((tool, args) == expected, "deterministic decision")
        if tool == "submit":
            trial = trials[n]
            n += 1
            check_grade(trial, args, spec)
            reply = feedback(trial)
            passed = trial["passed"]
        else:
            reply = window.reply(tool, args)
        require(event["reply"] == reply, "tool reply")
    require(
        type(row["submissions"]) is int and n == len(trials) == row["submissions"], "submissions"
    )
    require(type(row["map_chars"]) is int and row["map_chars"] == window.map_chars, "map payload")
    for key, value in comparison.usage(row.get("transport", [])).items():
        require(type(row[key]) is int and row[key] == value, "billed response counts")
    stopped = (
        n == (1 if local else BUDGET["submissions"])
        or len(events) == BUDGET["actions"]
        or used >= BUDGET["reported_tokens"]
    )
    if row["runtime"] is not None:
        require(
            not local
            and not passed
            and not stopped
            and bool(row["runtime"])
            and row["status"] == "runtime_error",
            "runtime attribution",
        )
    else:
        require(
            (passed or stopped) and row["status"] == ("passed" if passed else "budget_exhausted"),
            "stop attribution",
        )


def validate(data):
    schema = json.loads(Path(__file__).with_name("paired.schema.json").read_bytes())
    error = next(Draft202012Validator(schema).iter_errors(data), None)
    if error is not None:
        raise ValueError(f"Invalid paired archive at {error.json_path} ({error.validator})")
    plan = data["plan"]
    tasks = list(plan["tasks"])
    live = bool(plan["models"])
    expected = comparison.design(tasks, live, hybrid="hybrid" in plan["arms"])
    require(plan == expected and data["k"] == plan["k"], "paired plan")
    require(set(data["views"]) == set(tasks) == set(data["boards"]), "paired boards")
    require(data["input_sha256"] == input_hashes(data["views"]), "paired input digest")
    require(("admission" in data) == live, "admission mode")
    admitted = check_receipt(plan, data["admission"]) if live else []
    validate_journal(data, admitted)
    specs = registry()
    for task, views in data["views"].items():
        s = specs[task]["spec"]
        require(set(views) == {"legacy", "open"}, "map versions")
        legacy, current = views["legacy"], views["open"]
        brief = current["brief"]
        require(
            brief == {**legacy["brief"], "blocked_rule": open_map.RULE}
            and current["reference"] == legacy["reference"],
            "matched maps",
        )
        require(
            all(
                brief[f] == s[f]
                for f in ("window", "ends", "gap_limit_mm", "length_limit_mm", "width_mm")
            ),
            "brief",
        )
        require(
            data["boards"][task]
            == dict(
                window=s["window"],
                signal=s["signal"],
                reference=current["reference"],
                pads=brief["pads"],
                start=brief["start"],
                gap_limit_mm=s["gap_limit_mm"],
            ),
            "paired rendering",
        )
    for row in data["rows"]:
        validate_row(row, comparison.select(data["views"], row), specs[row["task"]]["spec"])
    require(data["coverage"] == pairs.summarize(plan, data["rows"]), "paired statistics")
