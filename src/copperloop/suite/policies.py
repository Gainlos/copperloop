"""Audit separate public-input participants. Never import or run a participant here."""

import json
import math
from collections import Counter
from hashlib import sha256

from ..functional import spice
from ..functional.calibration import TARGET
from ..functional.grade import assess, write_json
from ..receivers.audit import _result
from ..receivers.simulation import dc_deck
from ..receivers.spec import BOARDS, PROTOCOL
from ..sense.artifact import read_changes
from . import audit, pack, registry
from .audit import interval, read
from .pack import digest, require

RUN = "copperloop-public-actors-1"
MODES = ("nominal", "center", "envelope")
PROGRAM = "3d34d2dcf55e0b53d8ab6e296b66965f57f47cda57e4f6f0151f635df6f095db"


def observation(order, choices, values):
    task = order.circuit
    task.validate(choices)
    records = {p.ref: (choices[p.ref], p.a, p.b) for p in task.parts}
    _, probes = (spice.deck if order.dynamic else dc_deck)(task, records)
    data = [(*p, v) for p, v in zip(probes.values(), values, strict=True)]
    checked = assess(task, data)
    summary = _result(order, dict(choices=choices), dict(status="measured", values=values))
    summary["nominal_passed"] = checked["nominal_passed"]
    summary["limiting"] = min(checked["measurements"], key=lambda c: c["margin"])
    return summary, checked["measurements"]


def record(order, changes, trace, submitted, actual):
    task = order.circuit
    require(
        actual["protocol"] == PROTOCOL
        and actual["engines"] == TARGET
        and actual["project_sha256"] == order.source["digest"]
        and actual["task"] == order.key,
        "Verifier identity",
    )
    require(actual["submitted_sha256"] == submitted == trace["submission_sha256"], "Submission")
    check = actual["physical"]
    require(
        check["clean_delta"] and not any(check[k] for k in ("errors", "opens", "parity")),
        "Physical failure",
    )
    require(
        all(check[k] == actual["baseline"][k] for k in ("protected", "warning_signature")),
        "Changed protected objects",
    )
    require(all(check[k] == order.source[k] for k in ("drc", "erc")), "Changed warnings")
    require(
        {p.ref: [changes[p.ref], p.a, p.b] for p in task.parts} == check["devices"],
        "Binding mismatch",
    )
    values = [t["value"] for t in actual["measurements"]]
    outcome, measurements = observation(order, changes, values)
    require(measurements == actual["measurements"], "Measurement drift")
    require(
        all(
            outcome[k] == actual[k]
            for k in (
                "passed",
                "status",
                "gates",
                "worst_margin",
                "edit_count",
                "distinct_labels",
                "nominal_passed",
            )
        ),
        "Grade drift",
    )
    return dict(
        values=values,
        saved_sha256=actual["saved_sha256"],
        grade_sha256=audit.observation(actual)["grade_sha256"],
    )


def intake(bundle, plans, folder):
    t = read(folder / "result.json")
    lock = read(folder / "lock.json")
    name = lock["task"]["name"]
    require(
        lock == plans[name]
        and t["task_name"] == "copperloop/" + name
        and t["trial_name"] == folder.name
        and t["verifier_environment_mode"] == "separate",
        "Trial mismatch",
    )
    actor = lock["agent"]["name"]
    policy = actor.rsplit(":", 1)[-1].lower()
    info = t["agent_info"]
    require(
        policy in MODES
        and actor == "participants.actors:" + policy.title()
        and info == dict(name="cl-" + policy, version=PROGRAM, model_info=None),
        "Actor mismatch",
    )
    participant = bundle / name / "environment/public"
    task = registry.selected("receivers")[name]["case"]
    order = BOARDS[task]
    changes, submitted = read_changes(order.circuit, folder / "artifacts/work/changes.json")
    trace = read(folder / "agent/selection.json")
    for label, path in (
        ("requirements_sha256", participant / "requirements.json"),
        ("pcb_sha256", next((participant / "project").glob("*.kicad_pcb"))),
    ):
        require(trace[label] == sha256(path.read_bytes()).hexdigest(), "Different public inputs")
    require(
        trace["policy"] == policy
        and trace["selection"] == changes
        and trace["submission_sha256"] == submitted,
        "Wrong trace",
    )
    row = dict(
        name=name,
        policy=policy,
        task_digest=lock["task"]["digest"],
        program_sha256=PROGRAM,
        trace=trace,
        elapsed_ms=interval(t),
        participant_ms=interval(t["agent_execution"]),
    )
    if t["exception_info"]:
        require(
            t["reward_valid"] is False and not (folder / "verifier/grade.json").exists(),
            "Ambiguous verdict",
        )
        error = t["exception_info"]["exception_type"]
        category = "budget_exhausted" if error == "AgentTimeoutError" else "runtime_error"
        return dict(**row, issue=category, error=error)
    require(t["reward_valid"] is True, "Missing reward")
    actual = read(folder / "verifier/grade.json")
    reward = t["verifier_result"]["rewards"]["reward"]
    require(
        reward == float((folder / "verifier/reward.txt").read_text()) == int(actual["passed"]),
        "Reward mismatch",
    )
    return dict(**row, **record(order, changes, trace, submitted, actual))


def collect(bundle, jobs, modes):
    tasks = registry.selected("receivers")
    tags = {k: audit.identity(bundle / k) for k in tasks}
    found = {}
    for path in sorted(jobs.glob("*/lock.json")):
        plan = read(path)
        require(
            plan["harbor"]["version"] == audit.HARNESS and plan["retry"]["max_retries"] == 0,
            "Harness version or retries",
        )
        batch = {p["task"]["name"]: p for p in plan["trials"]}
        require(
            batch.keys() == tasks.keys()
            and len(plan["trials"]) == len(tasks)
            and len({v["agent"]["name"] for v in batch.values()}) == 1,
            "Incomplete plan",
        )
        for name, spec in batch.items():
            audit.constraints(spec, tags[name])
        trials = list(path.parent.glob("*/*result.json"))
        require(len(trials) == len(tasks), "Incomplete results")
        for file in trials:
            row = intake(bundle, batch, file.parent)
            key = row["policy"], row["name"]
            require(key not in found, "Duplicate result")
            found[key] = row
    expected = [(a, k) for a in modes for k in tasks]
    require(found.keys() == set(expected), "Mismatched study")
    return [found[k] for k in expected]


def point(row, task):
    order = BOARDS[task]
    trace = row["trace"]
    require(row["program_sha256"] == PROGRAM and row["policy"] == trace["policy"], "Program")
    require(
        0 <= row["participant_ms"] <= row["elapsed_ms"] and row["participant_ms"] <= 300000,
        "Timing",
    )
    require(
        trace["eligible"] > 0
        and trace["eligible"] <= trace["examined"] == math.prod(trace["branches"]),
        "Search accounting",
    )
    bindings = {}
    for p, branch in zip(trace["ports"], order.branches, strict=True):
        refs = {"series_R": branch.series, "shunt_R": branch.shunt}
        if order.dynamic:
            refs["shunt_C"] = branch.extra[0][0]
        require({k: v[0] for k, v in p["bindings"].items()} == refs, "Discovered references")
        bindings.update(p["bindings"].values())
    choices = trace["selection"]
    changes = {k: v for k, v in choices.items() if v != bindings[k]}
    payload = (json.dumps(changes, sort_keys=True) + "\n").encode()
    require(
        trace["submission_sha256"] == sha256(payload).hexdigest()
        and choices == order.circuit.initial | changes,
        "Final changes",
    )
    info = dict(
        task=task,
        policy=row["policy"],
        participant_ms=row["participant_ms"],
        eligible=trace["eligible"],
        predicted=trace["margin"],
        submitted=trace["submission_sha256"],
    )
    if "issue" in row:
        require(
            row["issue"] in ("runtime_error", "budget_exhausted") and "values" not in row,
            "Unscored results cannot have measurements",
        )
        return dict(**info, passed=None, status=row["issue"])
    result, _ = observation(order, choices, row["values"])
    require(not result["disagreements"], "Independent model disagrees")
    return dict(**info, **result)


def summarize(data):
    tasks = registry.selected("receivers")
    rows = data["trials"]
    earlier = data["prior"]

    def group(raw, modes):
        require(
            [(r["policy"], r["name"]) for r in raw] == [(m, k) for m in modes for k in tasks],
            "Plan coverage",
        )
        return [point(r, tasks[r["name"]]["case"]) for r in raw]

    result = group(rows, MODES)
    prior = group(earlier, ("nominal",)) if earlier else []
    for name in tasks:
        paired = [r for r in rows + earlier if r["name"] == name]
        require(
            len(
                {
                    (r["task_digest"], r["trace"]["pcb_sha256"], r["trace"]["requirements_sha256"])
                    for r in paired
                }
            )
            == 1,
            "Unpaired input",
        )
        if earlier:
            pair = [r for r in paired if r["policy"] == "nominal"]
            require(pair[0]["trace"] == pair[1]["trace"], "Different replay")
            if "issue" not in pair[1]:
                require(
                    pair[0].get("grade_sha256") == pair[1]["grade_sha256"],
                    "Different repeated grade",
                )

    def stats(points):
        return dict(
            observed=sum(r["passed"] is not None for r in points),
            passed=sum(r["passed"] is True for r in points),
            failed_tasks=sum(r["passed"] is False for r in points),
            runtime_errors=sum(r["status"] == "runtime_error" for r in points),
            budget_exhausted=sum(r["status"] == "budget_exhausted" for r in points),
            probes=sum(r.get("probes", 0) for r in points),
            status=dict(Counter(r["status"] for r in points)),
        )

    return dict(
        protocol=RUN,
        program_sha256=PROGRAM,
        models=0,
        harbor=audit.HARNESS,
        study_sha256=digest(data),
        source_projects=4,
        primary=stats(result),
        prior=stats(prior),
        by_policy={k: stats([r for r in result if r["policy"] == k]) for k in MODES},
        distinct_submissions=len({(r["task"], r["submitted"]) for r in result}),
        complete=all(r["passed"] is not None for r in result),
        trials=result,
    )


def generate(bundle, jobs, image, out, prior=None):
    pack.verify(bundle, image, track="receivers")
    for source in (bundle, jobs, prior):
        if source:
            require(not out.resolve().is_relative_to(source.resolve()), "Separate output directory")
    data = dict(
        trials=collect(bundle, jobs, MODES),
        prior=collect(bundle, prior, ("nominal",)) if prior else [],
    )
    result = summarize(data)
    out.mkdir(exist_ok=False, parents=True)
    write_json(out / "evidence.json", data)
    write_json(out / "summary.json", result)
    return result


def check(archive):
    data = read(archive / "evidence.json")
    result = summarize(data)
    require(result == read(archive / "summary.json"), "Policy summary")
    return result
