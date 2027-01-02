"""Trace actual electrical self-checks separately from the independent saved-board grade."""

import math
from collections import Counter
from pathlib import Path

from ..functional.grade import write_json
from ..functional.spec import corners
from ..receivers.solver import predicted
from ..receivers.spec import BOARDS
from ..suite import policies, registry
from ..suite.pack import digest, require
from . import archive, plan

PROTOCOL = "copperloop-receiver-readback-1"
SPEC = plan.read(Path(__file__).with_name("readback.json"))


def verify_readings(bench, trace, mode):
    """Check the entire announced scope independently before consulting native outcomes."""
    choices = trace["choices"]
    task = bench.circuit
    task.validate(choices)
    require(
        trace.keys() == {"mode", "submission_sha256", "choices", "order", "failed", "readings"}
        and mode in ("typical", "full")
        and trace["mode"] == mode
        and trace["order"] == list(task.initial),
        "Self-check scope or corner order changed",
    )
    expected = predicted(bench, choices)
    checked = {}
    inputs = (
        (s.key, label, t)
        for s in task.scenarios
        for label, _ in corners(task)
        if label == "nominal" or mode == "full"
        for t in s.checks
    )
    for point, (scene, label, test) in zip(trace["readings"], inputs, strict=True):
        key = (scene, label, test.signal, test.us)
        require(
            isinstance(point, list) and len(point) == 5 and tuple(point[:4]) == key,
            "Condition missing, reordered or duplicated",
        )
        value = point[4]
        require(
            type(value) is float
            and math.isclose(value, expected[scene, label, test], abs_tol=1e-12, rel_tol=1e-10),
            "Recorded self-check does not match analytical circuit",
        )
        checked[key] = (value, test.low <= value <= test.high)
    require(
        type(trace["failed"]) is int
        and trace["failed"] == sum(not ok for _, ok in checked.values()),
        "Inconsistent self-check verdict",
    )
    return checked


def compare(bench, own, native):
    """Join by physical condition, never by nearest reading or by score."""
    require(
        own["choices"] == native["choices"]
        and own["submission_sha256"] == native["submission_sha256"],
        "Stale self-check",
    )
    checks = verify_readings(bench, own, own["mode"])
    result, measurements = policies.observation(bench, native["choices"], native["values"])
    categories = Counter()
    linked = []
    for m in measurements:
        key = tuple(m[k] for k in ("scenario", "corner", "signal", "us"))
        if key in checks:
            estimate, ok = checks.pop(key)
            category = (
                ("confirmed" if ok else "false_alarm")
                if m["passed"]
                else ("missed" if ok else "detected")
            )
        else:
            estimate = None
            category = "uncovered_pass" if m["passed"] else "uncovered_failure"
        categories[category] += 1
        linked.append(dict(**m, forecast=estimate, category=category))
    require(not checks, "Unmatched self-check")
    return dict(
        checked_file=own["submission_sha256"],
        choices=own["choices"],
        order=own["order"],
        mode=own["mode"],
        comparison_trial=native["trial_id"],
        native_status=native["status"],
        checked=len(own["readings"]),
        total=len(measurements),
        warned=own["failed"],
        categories=dict(categories),
        limiting=min(linked, key=lambda m: m["margin"]),
        exceptions=[m for m in linked if m["category"] not in ("confirmed", "uncovered_pass")],
        native_conflicts=len(result["disagreements"]),
    )


def stages(row, events):
    """Validate the three fixed policies. Selection logs alone never earn coverage."""
    require(isinstance(events, list) and len(events) in (2, 4), "Missing or extra self-check")
    samples = []
    actor, task = row["actor"], row["task"]
    mode = "typical" if actor == "typical" else "full"
    for i in range(0, len(events), 2):
        choice = "envelope" if i else "nominal"
        writer, reader = events[i : i + 2]
        for step, program, arg in ((writer, "receiver", choice), (reader, "selfcheck", mode)):
            require(
                step.keys() == {"program", "option", "result", "elapsed_ns"}
                and step["program"] == program
                and step["option"] == arg
                and type(step["elapsed_ns"]) is int
                and 0 < step["elapsed_ns"] <= 120_000_000_000,
                "Wrong step or duration",
            )
        write = writer["result"]
        require(
            digest(write) == SPEC["selection_sha256"][choice][task],
            "Script output differs from the pinned public policy",
        )
        own = reader["result"]
        require(
            own["mode"] == mode
            and own["choices"] == write["selection"]
            and own["submission_sha256"] == write["submission_sha256"],
            "Stale self-check or missing conditions",
        )
        samples.append(own)
    require(
        (actor == "respond" and samples[0]["failed"] > 0) == (len(samples) == 2),
        "Missing recheck or unprompted revision",
    )
    require(
        sum(e["elapsed_ns"] for e in events) <= (row["participant_ms"] + 1) * 1_000_000,
        "Events exceed participant time",
    )
    return samples


def classify(ordered, records):
    """Use a matched final artifact as the reference for a superseded draft."""
    controls = {(r["task"], r["repeat"]): r for r in records if r["actor"] == "typical"}
    sessions = []
    for row, events in zip(records, ordered, strict=True):
        identity = {k: row[k] for k in ("actor", "task", "repeat", "status")}
        if "values" not in row:
            require(events is None, "Cannot certify an unmeasured submission")
            sessions.append(dict(**identity, checks=[], revised=None, recovered=None))
            continue
        own = stages(row, events)
        bench = BOARDS[registry.selected("receivers")[row["task"]]["case"]]
        control = controls[row["task"], row["repeat"]]
        final = compare(bench, own[-1], row)
        checks = [final]
        revised = len(own) == 2
        recovered = False
        if revised:
            if "values" in control:
                first = compare(bench, own[0], control)
                recovered = control["status"] == "electrical_failure" and row["status"] == "pass"
                checks.insert(0, first)
            else:
                # Missing comparator cannot be inferred from the script or another repeat.
                verify_readings(bench, own[0], "full")
                checks.insert(0, None)
                recovered = None
        sessions.append(
            dict(
                **identity,
                trial_id=row["trial_id"],
                checks=checks,
                revised=revised,
                recovered=recovered,
            )
        )
    return sessions


def totals(sessions):
    covered = [s for s in sessions if s["checks"]]

    def combine(rows):
        rows = list(rows)
        cats = Counter()
        for r in rows:
            cats.update(r["categories"])
        return dict(
            assessed=len(rows),
            checked=sum(r["checked"] for r in rows),
            total=sum(r["total"] for r in rows),
            categories=dict(cats),
            warnings=sum(r["warned"] > 0 for r in rows),
        )

    return dict(
        planned=len(sessions),
        unmeasured=len(sessions) - len(covered),
        initial=combine(s["checks"][0] for s in covered if s["checks"][0]),
        revised=sum(s["revised"] for s in covered),
        missing_reference=sum(s["recovered"] is None for s in covered),
        recovered=sum(s["recovered"] is True for s in covered),
        final=combine(s["checks"][-1] for s in covered),
    )


def summarize(paired, records, traces):
    require(
        digest(paired["actors"]) == SPEC["actors_sha256"]
        and list(paired["actors"]) == ["typical", "observe", "respond"]
        and paired["k"] == 3
        and paired["records_sha256"] == digest(records),
        "Wrong paired experiment",
    )
    require(traces.keys() == {"steps", "slots"}, "Unexpected trace data")
    used = set()
    ordered = []
    for row, slot in zip(records, traces["slots"], strict=True):
        if "values" not in row:
            require(slot is None, "Self-check attached to ungraded slot")
            ordered.append(None)
            continue
        require(
            slot.keys() == {"trial_id", "sequence", "durations_ns"}
            and slot["trial_id"] == row["trial_id"],
            "Trace belongs to another trial",
        )
        events = []
        for key, elapsed in zip(slot["sequence"], slot["durations_ns"], strict=True):
            step = traces["steps"].get(key)
            require(
                step is not None and digest(step) == key and "elapsed_ns" not in step,
                "Missing or modified event",
            )
            events.append(dict(**step, elapsed_ns=elapsed))
            used.add(key)
        ordered.append(events)
    require(used == traces["steps"].keys(), "Unused event")
    sessions = classify(ordered, records)
    return dict(
        protocol=PROTOCOL,
        paired_sha256=digest(paired),
        traces_sha256=digest(traces),
        arms={a: totals([s for s in sessions if s["actor"] == a]) for a in paired["actors"]},
        sessions=sessions,
    )


def collect(jobs, records):
    # The paired importer already checked the raw job tree, settings, trials and artifacts.
    folders = {}
    for path in jobs.glob("*/*/*/*/result.json"):
        uid = plan.read(path)["id"]
        require(uid not in folders, "Duplicate trial")
        folders[uid] = path.parent
    traces = dict(steps={}, slots=[])
    for row in records:
        if "values" not in row:
            traces["slots"].append(None)
            continue
        events = plan.read(folders[row["trial_id"]] / "agent/steps.json")
        slot = dict(trial_id=row["trial_id"], sequence=[], durations_ns=[])
        for event in events:
            slot["durations_ns"].append(event.pop("elapsed_ns"))
            key = digest(event)
            traces["steps"][key] = event
            slot["sequence"].append(key)
        traces["slots"].append(slot)
    return traces


def generate(schedule, bundle, jobs, out):
    require(
        not out.exists()
        and all(not out.resolve().is_relative_to(x.resolve()) for x in (bundle, jobs)),
        "Use a fresh output folder",
    )
    paired = archive.compile_jobs(schedule, bundle, jobs, out / "paired")
    records = plan.read(out / "paired/records.json")
    traces = collect(jobs, records)
    report = summarize(paired, records, traces)
    write_json(out / "steps.json", traces)
    write_json(out / "readback.json", report)
    return report


def check(folder):
    paired = archive.check(folder / "paired")
    records = plan.read(folder / "paired/records.json")
    result = summarize(paired, records, plan.read(folder / "steps.json"))
    require(
        digest(result) == digest(plan.read(folder / "readback.json")), "Readback summary mismatch"
    )
    return result
