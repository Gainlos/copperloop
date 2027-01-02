"""Read only a whitelist of Harbor evidence. No model, runner or verifier is launched."""

import re
from datetime import datetime

from ..functional.fixture import InvalidArtifact
from ..receivers.spec import BOARDS, PROTOCOL
from ..sense.artifact import read_changes
from ..suite import audit, policies, registry
from ..suite.pack import require
from .plan import read

USAGE = ("n_input_tokens", "n_cache_tokens", "n_output_tokens", "cost_usd")
DEADLINES = {"AgentTimeoutError", "BudgetExceededError", "OutputTokenExceededError"}
ISSUES = {"runtime_error", "budget_exhausted", "missing"}


def verify_actor(config, spec):
    require(config["name"] == spec["agent"], "Agent name differs from plan")
    live = spec["kind"] == "model"
    expected = f"{spec['provider']}/{spec['model']}" if live else None
    require(config.get("model_name") == expected, "Wrong model")
    # Only these two explicit adapter settings may vary between model arms.
    allowed = {k: spec[k] for k in ("api_protocol", "reasoning_effort")} if live else {}
    require(config["kwargs"] == allowed, "Model configuration changed")
    require(
        not any(v for k, v in config.items() if k not in ("name", "model_name", "kwargs")),
        "Unexpected agent configuration",
    )
    for k in ("override_timeout_sec", "override_setup_timeout_sec", "max_timeout_sec"):
        require(config.get(k) is None, "Agent timeout changed")


def verify_limits(config):
    require(
        config["timeout_multiplier"] == 1
        and not any(
            config.get(k) is not None
            for k in (
                "agent_timeout_multiplier",
                "verifier_timeout_multiplier",
                "agent_setup_timeout_multiplier",
                "environment_build_timeout_multiplier",
                "user_agent",
                "source_trial",
            )
        ),
        "Extra assistance, continuation or budget override",
    )
    require(
        not any(
            config.get(k)
            for k in (
                "artifacts",
                "override_error_policy",
                "extra_instruction_paths",
                "extra_instructions",
                "install_only",
                "bridge_inputs",
                "skills",
            )
        ),
        "Additional inputs",
    )
    env = config["environment"]
    require(
        env["type"] == "docker"
        and env["delete"] is True
        and not any(
            env.get(k)
            for k in (
                "mounts",
                "extra_docker_compose",
                "extra_allowed_hosts",
                "kwargs",
                "import_path",
            )
        )
        and all(v is None for k, v in env.items() if k.startswith("override_")),
        "Changed environment",
    )
    verifier = config["verifier"]
    require(
        verifier["disable"] is False
        and all(verifier.get(k) is None for k in ("override_timeout_sec", "max_timeout_sec")),
        "Verifier budget override",
    )


def plans(job, plan, spec):
    batch = read(job / "lock.json")
    require(
        batch["harbor"] == {"version": audit.HARNESS, "is_editable": False}
        and batch["retry"]["max_retries"] == 0
        and batch["n_concurrent_trials"] == 1,
        "Wrong Harbor version, concurrency or retry",
    )
    items = {item["task"]["name"]: item for item in batch["trials"]}
    require(
        len(items) == len(batch["trials"]) and items.keys() == plan["task_digests"].keys(),
        "Incomplete or duplicate plan",
    )
    for name, entry in items.items():
        verify_actor(entry["agent"], spec)
        verify_limits(entry)
        lock = {**entry, "agent": {**entry["agent"], "kwargs": {}}}
        audit.constraints(lock, plan["task_digests"][name])
    return items, datetime.fromisoformat(batch["created_at"])


def graded(folder, order, trial):
    grade = read(folder / "verifier/grade.json")
    require(
        grade["task"] == order.key
        and grade["protocol"] == PROTOCOL
        and grade["project_sha256"] == order.source["digest"],
        "Different verifier task",
    )
    status = grade["status"]
    if status == "runtime_error":
        require(grade["passed"] is None, "Ambiguous verifier error")
        return {"status": status, "error": "NativeVerifierError"}
    reward = trial["verifier_result"]["rewards"]["reward"]
    reward_file = folder / "verifier/reward.txt"
    require(
        type(grade["passed"]) is bool
        and type(reward) in (float, int)
        and not reward_file.is_symlink()
        and reward_file.stat().st_size < 100
        and reward == float(reward_file.read_text()) == int(grade["passed"]),
        "Reward mismatch",
    )
    path = folder / "artifacts/work/changes.json"
    try:
        choices, submitted = read_changes(order.circuit, path)
    except InvalidArtifact as exc:
        require(
            status == "invalid_artifact"
            and grade["passed"] is False
            and grade["reason"] == str(exc),
            "Invalid artifact verdict mismatch",
        )
        # Never include arbitrary malformed participant text in the public archive.
        return dict(status=status, reason=str(exc))
    require(grade["submitted_sha256"] == submitted, "Submission digest mismatch")
    result = dict(status=status, submission_sha256=submitted, choices=choices)
    if status == "physical_failure":
        actual = grade["physical"]
        require(
            grade["passed"] is False
            and (
                not actual["clean_delta"]
                or any(actual[k] != v for k, v in grade["baseline"].items())
            ),
            "False physical rejection",
        )
        return result
    recorded = policies.record(order, choices, result, submitted, grade)
    return {**result, **recorded}


def trial(folder, entry, spec, order):
    raw = read(folder / "result.json")
    require(
        read(folder / "lock.json") == entry
        and raw["trial_name"] == folder.name
        and raw["task_name"] == "copperloop/" + entry["task"]["name"]
        and raw["verifier_environment_mode"] == "separate",
        "Trial identity changed",
    )
    verify_limits(raw["config"])
    verify_actor(raw["config"]["agent"], spec)
    model = (
        None if spec["kind"] == "script" else dict(name=spec["model"], provider=spec["provider"])
    )
    require(
        raw["agent_info"] == dict(name=spec["name"], version=spec["version"], model_info=model),
        "Reported actor differs from plan",
    )
    run = raw["agent_execution"]
    usage = raw["agent_result"] or {}
    evidence = dict(
        trial_id=raw["id"],
        task_checksum=raw["task_checksum"],
        total_ms=audit.interval(raw),
        participant_ms=audit.interval(run) if run and run.get("finished_at") else None,
        usage={k: usage.get(k) for k in USAGE},
    )
    if raw["exception_info"] is not None:
        # Harbor may grade the last file after an agent timeout. Never let that
        # provisional grade erase the exhaustion or count as an observed task failure.
        error = raw["exception_info"]["exception_type"]
        require(re.fullmatch("[A-Za-z][A-Za-z0-9_.]{0,119}", error), "Invalid error class")
        result = dict(
            status="budget_exhausted" if error in DEADLINES else "runtime_error", error=error
        )
    else:
        require(raw["reward_valid"] is True, "Unaccounted absent reward")
        result = graded(folder, order, raw)
    return {**evidence, **result}


def jobs(plan, root):
    require(root.is_dir() and not root.is_symlink(), "Expected job tree")
    require(not any(p.is_symlink() for p in root.rglob("*")), "Linked job evidence")
    tasks = registry.selected("receivers")
    expected = {(b["actor"], str(b["repeat"])) for b in plan["batches"]}
    for folder in root.iterdir():
        require(folder.is_dir() and folder.name in plan["actors"], "Unplanned actor")
        for sub in folder.iterdir():
            require(sub.is_dir() and (folder.name, sub.name) in expected, "Unplanned batch")
    records = []
    previous = datetime.fromisoformat(plan["created_at"])
    for slot in plan["batches"]:
        actor = slot["actor"]
        spec = plan["actors"][actor]
        directory = root / actor / str(slot["repeat"])
        found = {}
        if directory.exists() and any(directory.iterdir()):
            dirs = list(directory.iterdir())
            require(len(dirs) == 1 and dirs[0].is_dir(), "Duplicate job")
            job = dirs[0]
            items, stamp = plans(job, plan, spec)
            require(stamp >= previous, "Pre-existing, overlapping or out-of-order batch")
            previous = stamp
            intervals = []
            for folder in sorted(d for d in job.iterdir() if d.is_dir()):
                entry = read(folder / "lock.json")
                label = entry["task"]["name"]
                require(
                    label in tasks and entry == items[label] and label not in found,
                    "Repeated, changed or extra attempt",
                )
                if not (folder / "result.json").exists():
                    require(not (folder / "verifier/grade.json").exists(), "Orphaned grade")
                    found[label] = {"status": "missing"}
                    continue
                found[label] = trial(folder, entry, spec, BOARDS[tasks[label]["case"]])
                raw = read(folder / "result.json")
                intervals.append(
                    tuple(
                        datetime.fromisoformat(raw[field])
                        for field in ("started_at", "finished_at")
                    )
                )
            for start, end in sorted(intervals):
                require(start >= previous, "Trial predates batch or overlaps another")
                previous = end
        for name in tasks:
            record = found.get(name, {"status": "missing"})
            records.append({**slot, "task": name, **record})
    return records
