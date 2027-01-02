"""Verify stored tool event chronology, native evidence and deterministic client replay."""

import asyncio
import json
import math
from collections import Counter
from hashlib import sha256
from xml.etree.ElementTree import ParseError

from ..functional import spice
from ..functional.calibration import TARGET
from ..functional.grade import assess, write_json
from ..receivers.audit import _intake, _result, require
from ..receivers.solver import solve
from ..receivers.spec import BOARDS
from . import policy
from .session import feedback, inspect, work_order
from .study import plan
from .view import MAX_ACTIONS, MAX_SUBMISSIONS, POLICIES, PROTOCOL, _opaque


def _order(bench):
    return json.loads(json.dumps(work_order(bench.public())))


def _submission(bench, mode, submitted):
    # Only for replaying the four specified controls. External agents may submit other maps.
    mapping = {}
    for ref in bench.circuit.initial:
        display = (
            ref if mode == "named" else ref[0] + _opaque(bench.source["digest"], "reference/" + ref)
        )
        mapping[display] = ref
    if not submitted.keys() <= mapping.keys():
        return None
    result = bench.circuit.initial | {mapping[k]: v for k, v in submitted.items()}
    bench.circuit.validate(result)
    return result


def _raw(folder, bench, trial, view):
    if not (folder / "session.json").is_file():
        return dict(**trial, issue="missing")
    summary = json.loads((folder / "session.json").read_bytes())
    require(
        summary["protocol"] == PROTOCOL and all(summary[k] == v for k, v in trial.items()),
        "session",
    )
    data = (folder / "events.jsonl").read_bytes()
    require(sha256(data).hexdigest() == summary["events_sha256"], "event_digest")
    order = (folder / "order.json").read_bytes()
    require(
        sha256(order).hexdigest() == summary["order_sha256"] and json.loads(order) == _order(bench),
        "brief",
    )
    logs = [json.loads(line) for line in data.splitlines()]
    if summary["status"] in ("runtime_error", "timeout"):
        return dict(**trial, issue=summary["status"], summary=summary, events=logs)
    attempts = []
    for event in logs:
        tool = event["tool"]
        args = event["args"]
        if tool == "submit_changes":
            path = folder / f"try-{len(attempts) + 1}"
            choices = _submission(bench, trial["view"], args["changes"])
            if choices is None:
                require(not path.exists() and event["grade_sha256"] is None, "invalid_reference")
                attempts.append(None)
                continue
            case = dict(task=bench.key, choices=choices, arm=trial["policy"])
            raw = _intake(path, bench, case)
            grade = (path / "evidence/grade.json").read_bytes()
            require(event["grade_sha256"] == sha256(grade).hexdigest(), "attempt_hash")
            attempts.append(raw)
        elif tool in ("component", "connections"):
            true = getattr(view, tool)(**args)
            actual = {
                k: v
                for k, v in event["reply"].items()
                if k not in ("state", "actions_left", "submissions_left")
            }
            require(actual == true and event["grade_sha256"] is None, "observation")
        else:
            raise ValueError("unknown_tool")
    require(
        {p.name for p in folder.glob("try-*")}
        == {f"try-{i}" for i, a in enumerate(attempts, 1) if a is not None},
        "attempt_folders",
    )
    return dict(**trial, events=logs, attempts=attempts, summary=summary)


def _grade(bench, trial, event, raw):
    choices = _submission(bench, trial["view"], event["args"]["changes"])
    if choices is None:
        require(raw is None and event["grade_sha256"] is None, "unexpected_evidence")
        return feedback(
            dict(status="invalid_artifact", passed=False, reason="invalid_reference_or_label")
        )
    require(raw and raw["status"] == "measured", "missing_evidence")
    case = dict(choices=choices, arm=trial["policy"], task=bench.key)
    point = _result(bench, case, raw)
    require(not point["disagreements"], "reference_disagreement")
    devices = {p.ref: (choices[p.ref], p.a, p.b) for p in bench.circuit.parts}
    from ..receivers.simulation import dc_deck

    _, probes = (spice.deck if bench.dynamic else dc_deck)(bench.circuit, devices)
    result = assess(
        bench.circuit, [(*p, v) for p, v in zip(probes.values(), raw["values"], strict=True)]
    )
    return feedback(dict(point, measurements=result["measurements"]))


async def _replay(trial):
    bench = BOARDS[trial["case"]]
    summary = trial["summary"]
    require(all(summary[k] == trial[k] for k in ("case", "view", "policy")), "identity")
    timeline = trial["events"]
    require(len(timeline) == summary["actions"] <= MAX_ACTIONS, "actions")
    require(len(trial["attempts"]) == summary["submissions"] <= MAX_SUBMISSIONS, "submissions")
    require(
        summary["events_sha256"]
        == sha256(
            b"".join((json.dumps(ev, allow_nan=False) + "\n").encode() for ev in timeline)
        ).hexdigest(),
        "transcript",
    )
    require(
        summary["order_sha256"]
        == sha256((json.dumps(_order(bench), indent=2) + "\n").encode()).hexdigest(),
        "work_order",
    )
    attempts = []
    position = 0
    state = "active"

    async def call(tool, args):
        nonlocal position, state
        require(state == "active" and position < len(timeline), "extra_action")
        event = timeline[position]
        position += 1
        require((event["number"], event["tool"], event["args"]) == (position, tool, args), "action")
        require(
            0 <= event["elapsed_s"] <= summary["elapsed_s"] and math.isfinite(summary["elapsed_s"]),
            "timing",
        )
        reply = event["reply"]
        if tool == "submit_changes":
            actual = _grade(bench, trial, event, trial["attempts"][len(attempts)])
            attempts.append(actual)
            if actual["passed"]:
                state = "passed"
            require(
                dict(
                    actual,
                    actions_left=reply["actions_left"],
                    submissions_left=reply["submissions_left"],
                    state=reply["state"],
                )
                == reply,
                "feedback",
            )
        if state == "active" and (position == MAX_ACTIONS or len(attempts) == MAX_SUBMISSIONS):
            state = "budget_exhausted"
        require(
            (reply["state"], reply["actions_left"], reply["submissions_left"])
            == (state, MAX_ACTIONS - position, MAX_SUBMISSIONS - len(attempts)),
            "budgets",
        )
        return reply

    arm = trial["policy"]
    replay = solve(bench, "joint") if arm == "replay" else None
    await policy.run(arm, _order(bench), call, replay=replay)
    if state == "active":
        state = "stopped_early"
    require(
        position == len(timeline)
        and summary["protocol"] == PROTOCOL
        and state == summary["status"]
        and len(attempts) == summary["submissions"],
        "terminal",
    )
    return dict(
        status=state,
        actions=position,
        submissions=len(attempts),
        outcomes=[a["status"] for a in attempts],
        first_pass=attempts[0]["passed"],
        recovered=not attempts[0]["passed"] and state == "passed",
        native=sum(a is not None for a in trial["attempts"]),
    )


def summarize(records):
    trials = plan()["trials"]
    results = []
    accepted = True
    for trial, raw in zip(trials, records, strict=True):
        require(all(raw[k] == v for k, v in trial.items()), "trial_order")
        if "issue" in raw:
            require(
                raw["issue"] in {"archive_error", "missing", "runtime_error", "timeout"},
                "unexpected_issue",
            )
            results.append(dict(**trial, status=raw["issue"], reason=raw.get("reason")))
            accepted = False
            continue
        result = asyncio.run(_replay(raw))
        results.append(dict(**trial, **result))
        expected = trial["policy"] in ("inspect", "repair") or (
            trial["policy"] == "replay" and trial["view"] == "named"
        )
        accepted &= (result["status"] == "passed") == expected
    totals = Counter(r["status"] for r in results)
    controls = {}
    for arm in POLICIES:
        selected = [r for r in results if r["policy"] == arm]
        controls[arm] = dict(
            sessions=len(selected),
            first_pass=sum(bool(r.get("first_pass")) for r in selected),
            final=sum(r["status"] == "passed" for r in selected),
            recovered=sum(bool(r.get("recovered")) for r in selected),
        )
    return dict(
        protocol=PROTOCOL,
        accepted=accepted,
        engines=TARGET,
        projects=4,
        models=0,
        counts=dict(totals),
        native_submissions=sum(r.get("native", 0) for r in results),
        controls=controls,
        trials=results,
    )


def audit(root, archive, out):
    require(
        not out.resolve().is_relative_to(archive.resolve()), "Separate evidence directory required"
    )
    study = plan()
    require(
        json.loads((archive / "plan.json").read_bytes()) == dict(**study, engines=TARGET), "plan"
    )
    records = []
    cached = {}
    for trial in study["trials"]:
        key, mode = trial["case"], trial["view"]
        folder = archive / key / mode / trial["policy"]
        try:
            if (key, mode) not in cached:
                cached[key, mode] = inspect(BOARDS[key], root, mode)
            record = _raw(folder, BOARDS[key], trial, cached[key, mode])
            if "issue" not in record:
                asyncio.run(_replay(record))
        except (
            KeyError,
            TypeError,
            IndexError,
            ValueError,
            OSError,
            RuntimeError,
            ParseError,
        ) as exc:
            record = dict(
                **trial,
                issue="archive_error",
                reason=str(exc)
                if type(exc) is ValueError and str(exc).isidentifier()
                else type(exc).__name__,
            )
        records.append(record)
    result = summarize(records)
    out.mkdir(parents=True, exist_ok=False)
    data = b"".join(
        (json.dumps(r, separators=(",", ":"), allow_nan=False) + "\n").encode() for r in records
    )
    (out / "sessions.jsonl").write_bytes(data)
    result["sessions_sha256"] = sha256(data).hexdigest()
    write_json(out / "summary.json", result)
    return result


def check(archive):
    data = (archive / "sessions.jsonl").read_bytes()
    try:
        result = summarize([json.loads(line) for line in data.splitlines()])
    except (KeyError, TypeError, IndexError, AttributeError, OverflowError, RecursionError) as exc:
        raise ValueError("Invalid control record") from exc
    result["sessions_sha256"] = sha256(data).hexdigest()
    require(result == json.loads((archive / "summary.json").read_bytes()), "summary")
    return result
