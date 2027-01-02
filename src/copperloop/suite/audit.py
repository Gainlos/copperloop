"""Reconcile complete Harbor jobs against the original direct control grades."""

import json
import re
from collections import Counter
from datetime import datetime
from hashlib import sha256
from pathlib import Path

from ..functional.grade import write_json
from .pack import digest, inventory, require, verify
from .registry import PROTOCOL, coverage, registry

HARNESS = "0.32.0"
EXPECTED = Path(__file__).with_name("controls.json")
ARMS = ("nop", "oracle")


def read(p):
    return json.loads(p.read_bytes())


def identity(task_directory):
    # Harbor 0.32.0 task digest for the strict single-step task format. Metadata in
    # bundle.json belongs to CopperLoop only. No ignore rules or other files admitted.
    leaves = inventory(task_directory)
    text = "".join(
        f"{name}\0{leaves[name]}\n"
        for name in sorted(leaves)
        if name != "bundle.json" and not name.endswith("/")
    )
    return "sha256:" + sha256(text.encode()).hexdigest()


def observation(grade):
    # Full grade, omitting only run-specific raw file hashes. The controller trace
    # remains comparable across process IDs, absolute paths and native timestamps.
    stable = {k: v for k, v in grade.items() if k not in ("files_sha256", "artifacts")}
    if "behavior" in grade:
        stable["events_sha256"] = grade["artifacts"]["events.json"]
    return dict(
        grade_sha256=digest(stable),
        status=grade["status"],
        passed=grade["passed"],
        measurements=len((grade.get("electrical", grade) or {}).get("measurements", [])),
        ticks=grade.get("behavior", {}).get("ticks", 0),
    )


def interval(times):
    a, b = (datetime.fromisoformat(times[k]) for k in ("started_at", "finished_at"))
    require(a.tzinfo and b.tzinfo and b >= a, "Invalid time range")
    return round((b - a).total_seconds() * 1000)


def files(folder, row, arm):
    root = folder / ("solution" if arm == "oracle" else "environment/public")
    return {name: sha256((root / name).read_bytes()).hexdigest() for name in row["submission"]}


def read_trial(folder, lock, row, reference):
    trial = read(folder / "result.json")
    agent = lock["agent"]["name"]
    name = row["name"]
    require(
        read(folder / "lock.json") == lock and trial["agent_info"]["name"] == agent,
        "Trial plan changed",
    )
    require(
        trial["task_name"] == "copperloop/" + name and trial["trial_name"] == folder.name,
        "Task identity",
    )
    require(trial["verifier_environment_mode"] == "separate", "Shared verifier")
    require(trial["exception_info"] is None and trial["reward_valid"] is True, "Incomplete trial")
    actual = read(folder / "verifier/grade.json")
    require(
        actual["task"] == row["case"] and actual["passed"] is (agent == "oracle"),
        "Unexpected control",
    )
    reward = trial["verifier_result"]["rewards"]["reward"]
    require(
        type(reward) in (float, int)
        and reward == float((folder / "verifier/reward.txt").read_text()) == int(actual["passed"]),
        "Reward mismatch",
    )
    artifacts = inventory(folder / "artifacts/work")
    require(artifacts == reference, "Submitted files differ")
    return dict(
        arm=agent,
        name=name,
        task_digest=lock["task"]["digest"],
        task_checksum=trial["task_checksum"],
        artifact_sha256=digest(artifacts),
        total_ms=interval(trial),
        verifier_ms=interval(trial["verifier"]),
        **observation(actual),
    )


def constraints(lock, tag):
    require(
        lock["task"]["type"] == "local" and lock["task"]["digest"] == tag, "Task package changed"
    )
    require(
        lock["verifier"] == dict(disable=False, environment_mode="separate"),
        "Verifier configuration",
    )
    env = lock["environment"]
    require(
        env["type"] == "docker"
        and not env["extra_docker_compose"]
        and not env["extra_allowed_hosts"]
        and not env["kwargs"],
        "Environment configuration",
    )
    require(
        not any(
            lock.get(f) for f in ("skills", "extra_instructions", "bridge_inputs", "install_only")
        )
        and lock["timeout_multiplier"] == 1,
        "Additional input",
    )
    actor = lock["agent"]
    require(
        not any(actor.get(f) for f in ("skills", "mcp_servers", "extra_allowed_hosts", "kwargs")),
        "Unexpected assistance",
    )


def slice_jobs(tasks, bundle, jobs):
    identifiers = {name: identity(bundle / name) for name in tasks}
    runs = {}
    for path in sorted(jobs.glob("*/lock.json")):
        batch = read(path)
        require(
            batch["harbor"]["version"] == HARNESS and batch["retry"]["max_retries"] == 0,
            "Unexpected harness or retry configuration",
        )
        actors = {t["agent"]["name"] for t in batch["trials"]}
        require(len(actors) == 1 and actors.issubset(ARMS), "Unexpected agent")
        arm = actors.pop()
        require(arm not in runs, "Duplicate job")
        plans = {p["task"]["name"]: p for p in batch["trials"]}
        require(
            plans.keys() == tasks.keys() and len(plans) == len(batch["trials"]), "Incomplete plan"
        )
        for k, t in plans.items():
            constraints(t, identifiers[k])
        observed = {}
        for result in sorted(path.parent.glob("*/result.json")):
            label = read(result)["task_name"].removeprefix("copperloop/")
            require(label in tasks and label not in observed, "Duplicate or extra trial")
            observed[label] = result.parent
        require(observed.keys() == tasks.keys(), "Missing control")
        runs[arm] = (plans, observed)
    require(runs.keys() == set(ARMS), "Missing control job")
    return [
        read_trial(runs[a][1][k], runs[a][0][k], r, files(bundle / k, r, a))
        for k, r in tasks.items()
        for a in ARMS
    ]


def summarize(records):
    tasks = registry()
    expected = read(EXPECTED)
    require(expected.keys() == tasks.keys(), "Recorded controls differ from suite")
    keys = [(k, a) for k in tasks for a in ARMS]
    require(
        [(t["name"], t["arm"]) for t in records] == keys, "Missing, reordered or duplicate trials"
    )
    task_hashes = {}
    for row in records:
        k, a = row["name"], row["arm"]
        target = expected[k][a]
        require(
            all(row[f] == value for f, value in target.items())
            and row["passed"] is (a == "oracle"),
            f"{k} {a} differs from direct evidence",
        )
        pair = row["task_digest"], row["task_checksum"]
        require(
            re.fullmatch("sha256:[0-9a-f]{64}", pair[0])
            and re.fullmatch("[0-9a-f]{64}", pair[1])
            and task_hashes.setdefault(k, pair) == pair,
            "Unmatched task fingerprints",
        )
        require(
            all(type(row[f]) is int for f in ("total_ms", "verifier_ms"))
            and 0 <= row["verifier_ms"] <= row["total_ms"],
            "Invalid timing",
        )
    require(len(set(task_hashes.values())) == len(tasks), "Task identities collided")
    return dict(
        protocol=PROTOCOL,
        harbor=HARNESS,
        engines=dict(kicad="10.0.8", ngspice="44.2"),
        scope="transport_controls",
        verifier="separate",
        models=0,
        coverage=coverage(tasks),
        registry_sha256=digest(tasks),
        trials=len(records),
        counts=dict(Counter(t["status"] for t in records)),
        measurements=sum(t["measurements"] for t in records),
        controller_ticks=sum(t["ticks"] for t in records),
        verifier_ms=sum(t["verifier_ms"] for t in records),
        records_sha256=digest(records),
    )


def audit(bundle, jobs, image, out):
    for src in (bundle, jobs):
        require(not out.resolve().is_relative_to(src.resolve()), "Choose a new audit folder")
    verify(bundle, image, oracle=True)
    records = slice_jobs(registry(), bundle, jobs)
    result = summarize(records)
    out.mkdir(parents=True, exist_ok=False)
    write_json(out / "trials.json", records)
    write_json(out / "summary.json", result)
    return result


def check(archive):
    try:
        result = summarize(read(archive / "trials.json"))
        require(result == read(archive / "summary.json"), "Invalid transport summary")
        return result
    except (KeyError, IndexError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("Malformed transport archive") from exc
