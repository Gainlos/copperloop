"""Validate archived decisions separately from independent KiCad re-execution."""

import json
from collections import Counter
from pathlib import Path
from tempfile import TemporaryDirectory

from ..trial import kicad_version
from . import comparison, open_map, open_study
from .board import Route, submit
from .matrix import CALIBRATED_PROTOCOL, calibrated, design, render_board, schedule
from .metrics import summarize
from .registry import prepare, registry
from .session import LIMITS, compact, feedback, parse_action
from .spatial import inspect, public, solve


def require(ok, label):
    if not ok:
        raise ValueError(f"Evaluation archive mismatch: {label}")


def verify_grade(trial, spec):
    # Offline: trust recorded measurements, but never trust the aggregate verdict.
    if trial["outcome"] == "invalid":
        require(
            trial == dict(passed=False, outcome="invalid", points=[], metrics=None), "invalid trial"
        )
        return
    checks = trial["checks"]
    for key in ("chain", "reference", "locked", "drc", "connected", "no_dangling"):
        require(type(checks[key]) is bool, "gate")
    require(all(type(t) is bool for t in checks.values()), "gate type")
    metrics = trial["metrics"]
    if not checks["chain"]:
        outcome = "topology"
    elif not checks["reference"]:
        outcome = "no_ground"
    elif not all(checks.values()):
        outcome = "base_failed"
    elif metrics is None:
        outcome = "unmeasurable"
    else:
        from ..return_path.geometry import EPS

        require(not trial["errors"] and not trial["opens"], "DRC counts")
        require(
            0 <= metrics["gap_mm"] <= metrics["exposed_mm"] <= metrics["length_mm"], "gap range"
        )
        require(metrics["length_mm"] <= spec["length_limit_mm"] + EPS + 1e-6, "length")
        outcome = "projection" if metrics["gap_mm"] > spec["gap_limit_mm"] + EPS else "passed"
    require(trial["outcome"] == outcome, "gate attribution")
    require(trial["passed"] is (outcome == "passed"), "gate verdict")


def check_row(row, view, spec, suggestion):
    events = row["events"]
    arm = row["arm"]
    control = arm in ("naive", "solver")
    require(len(events) <= LIMITS["actions"], "action budget")
    maps = inspect(view, "both") if row["regime"] == "direct" else {}
    usage = Counter()
    n = 0
    stop = False
    for event in events:
        require(not stop, "event after stop")
        for name in ("input_tokens", "output_tokens"):
            count = event[name]
            require(
                type(count) is int and count >= 0 and (not control or count == 0), "token count"
            )
            usage[name] += count
        tool, args = event["tool"], event["args"]
        require(parse_action(compact(dict(tool=tool, **args))) == (tool, args), "action")
        if control:
            if not maps:
                require((tool, args) == ("inspect_window", dict(area="both")), "control inspection")
            else:
                a, b = spec["ends"]
                naive = [] if a[0] == b[0] or a[1] == b[1] else [[b[0], a[1]]]
                expected = naive if arm == "naive" else suggestion
                require(tool == "submit" and args == dict(waypoints=expected), "control decision")
        if tool == "submit":
            trial = row["attempts"][n]
            n += 1
            verify_grade(trial, spec)
            if trial.get("checks", {}).get("chain"):
                points = Route(**args).path(spec["ends"])
                require(trial["points"] == points, "submission coordinates")
            reply = feedback(trial)
            stop = trial["passed"] or n == LIMITS["submissions"] or control
        elif tool == "inspect_window":
            reply = inspect(view, args["area"])
            maps.update(reply)
        elif tool == "propose_route" and arm == "hybrid" and len(maps) == 2:
            reply = dict(waypoints=suggestion)
        else:
            reply = {
                "error": "Use an allowed action. Inspect both maps before requesting a suggestion."
            }
        require(reply == event["reply"], "action reply")
        stop = stop or usage.total() >= LIMITS["reported_tokens"]
    require(n == len(row["attempts"]), "missing submission")
    for name in ("input_tokens", "output_tokens"):
        require(usage[name] == row[name], "token total")
    if row["status"] == "runtime_error":
        require(
            not control and not stop and len(events) < LIMITS["actions"] and bool(row["runtime"]),
            "runtime",
        )
    else:
        require(row["runtime"] is None and (stop or len(events) == LIMITS["actions"]), "early stop")


def validate(data):
    plan = data["plan"]
    if plan.get("protocol") == comparison.PROTOCOL:
        from . import comparison_audit

        return comparison_audit.validate(data)
    tasks = list(plan["tasks"])
    from .gate20 import PROTOCOL as ISOLATED

    require(data["k"] == plan["k"], "repeats")
    require(set(data["views"]) == set(data["boards"]) == set(tasks), "task coverage")
    current = plan.get("protocol") == open_study.PROTOCOL
    if current:
        require(data["input_sha256"] == open_study.input_hashes(data["views"]), "map digest")
        require(plan == open_study.design(tasks, bool(plan["models"])), "open-map protocol")
        if plan["models"]:
            from .lane_audit import validate_lanes

            observed = validate_lanes(data)
        else:
            require(data["statistics"] == summarize(data["rows"], data["k"]), "statistics")
            observed = schedule(plan)
    elif plan.get("protocol") == ISOLATED:
        from .lane_audit import validate_lanes

        observed = validate_lanes(data)
    else:
        live = bool(plan["models"])
        expected = (
            calibrated(tasks, cohort=plan.get("cohort"))
            if live and plan.get("protocol") == CALIBRATED_PROTOCOL
            else design(tasks, live)
        )
        require(plan == expected, "protocol")
        require(data["statistics"] == summarize(data["rows"], data["k"]), "statistics")
        observed = schedule(plan)
    specs = registry()
    suggestions = {}
    for k, view in data["views"].items():
        s = specs[k]["spec"]
        rendered = data["boards"][k]
        require(
            rendered
            == dict(
                window=s["window"],
                signal=s["signal"],
                reference=view["reference"],
                pads=view["brief"]["pads"],
                start=view["brief"]["start"],
                gap_limit_mm=s["gap_limit_mm"],
            ),
            "board",
        )
        require(
            all(
                view["brief"][field] == s[field]
                for field in ("window", "ends", "gap_limit_mm", "length_limit_mm", "width_mm")
            ),
            "brief",
        )
        if current:
            require(view["brief"].get("blocked_rule") == open_map.RULE, "open obstacle semantics")
        suggestions[k] = open_map.solve(view) if current else solve(view)
    for row, expected in zip(data["rows"], observed, strict=True):
        require(all(row[k] == v for k, v in expected.items()), "scheduled identity")
        k = row["task"]
        check_row(row, data["views"][k], specs[k]["spec"], suggestions[k])


def replay(data, cache):
    """Replay every distinct submitted route from trusted sources, including rejects."""
    require(kicad_version() == data["kicad"], "KiCad version")
    with TemporaryDirectory() as tmp:
        folder = Path(tmp)
        boards = {k: prepare(k, folder / k, cache) for k in data["plan"]["tasks"]}
        for k, b in boards.items():
            protocol = data["plan"]["protocol"]
            if protocol == comparison.PROTOCOL:
                view = comparison.maps(b)
                display = view["open"]
            else:
                view = open_map.public(b) if protocol == open_study.PROTOCOL else public(b)
                display = view
            require(
                view == data["views"][k] and render_board(b, display) == data["boards"][k],
                "native geometry",
            )
        grades = {}
        for row in data["rows"]:
            k = row["task"]
            submits = [
                event["args"]["waypoints"] for event in row["events"] if event["tool"] == "submit"
            ]
            for trial, pts in zip(row["attempts"], submits, strict=True):
                key = (k, compact(pts))
                if key not in grades:
                    grades[key] = submit(boards[k], pts, folder / f"trial-{len(grades):04d}")
                require(grades[key] == trial, f"replayed {k} trial")
        return len(grades)


def read_archive(path):
    try:
        data = json.loads(path.read_bytes())
        compact(data)
        validate(data)
    except (KeyError, IndexError, TypeError, AttributeError, OverflowError, RecursionError) as exc:
        raise ValueError("Malformed benchmark archive") from exc
    return data


def report(data, dest, *, physical=False):
    template = Path(__file__).with_name("dashboard.html").read_text(encoding="utf-8")
    label = "KiCad 重新执行" if physical else "离线复核归档，未重新执行 KiCad"
    payload = compact(dict(**data, evidence=label)).replace("<", "\\u003c")
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(template.replace("__EVAL_DATA__", payload), encoding="utf-8")
