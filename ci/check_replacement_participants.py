"""Compare public K01 programs with direct controls on identical production files."""

import argparse
import json
from hashlib import sha256
from pathlib import Path
from runpy import run_path

from copperloop.functional.grade import write_json
from copperloop.replacement import assembly, spec
from copperloop.suite import audit
from copperloop.suite.pack import digest, require

PROGRAMS = Path(__file__).resolve().parents[1] / "participants"
CONTROL = {"greedy": "sequential", "global": "joint"}


def check(public, private, jobs, study):
    require(not (public / "solution").exists(), "Private solution in public task")
    participants = audit.inventory(public / "environment")
    require(participants == audit.inventory(private / "environment"), "Mismatched participant task")
    require(
        (public / "instruction.md").read_bytes() == (private / "instruction.md").read_bytes(),
        "Changed instructions",
    )
    task_digest = audit.identity(public)
    participant = public / "environment/public"
    requirements = audit.read(participant / "requirements.json")
    require(requirements == spec.public(), "Different catalogue")
    code = run_path(str(PROGRAMS / "supply.py"))
    version = sha256(
        b"".join(
            sha256((PROGRAMS / name).read_bytes()).digest() for name in ("receiver.py", "supply.py")
        )
    ).hexdigest()
    boards = {}
    for key, order in requirements["boards"].items():
        (board,) = (participant / key).glob("*.kicad_pcb")
        boards[key] = code["extract"](board, order)
    found = {}
    for path in sorted(jobs.glob("*/lock.json")):
        batch = audit.read(path)
        require(
            batch["harbor"]["version"] == audit.HARNESS and batch["retry"]["max_retries"] == 0,
            "Unexpected runner",
        )
        (entry,) = batch["trials"]
        audit.constraints(entry, task_digest)
        (trial,) = path.parent.glob("*/result.json")
        record = audit.read(trial)
        observed = record["agent_info"]
        policy = observed["name"].removeprefix("cl-supply-")
        require(policy in CONTROL and policy not in found, "Unknown participant or duplicate")
        require(
            entry["agent"]["name"] == "participants.production:" + policy.title()
            and observed == dict(name="cl-supply-" + policy, version=version, model_info=None),
            "Actor identity",
        )
        directory = trial.parent
        require(
            audit.read(directory / "lock.json") == entry
            and record["trial_name"] == directory.name
            and record["task_name"] == "copperloop/replacement-k01",
            "Trial identity",
        )
        require(
            record["verifier_environment_mode"] == "separate"
            and record["exception_info"] is None
            and record["reward_valid"] is True,
            "Incomplete verifier",
        )
        choice, files = assembly.read(directory / "artifacts/work")
        ref = study / CONTROL[policy]
        require((choice, files) == assembly.read(ref), "Control and participant submissions differ")
        trace = audit.read(directory / "agent/selection.json")
        expected = code["propose"](requirements, boards, policy)
        require(
            digest(trace) == digest(dict(policy=policy, bindings=boards, files=files, **expected))
            and choice == trace["assignment"],
            "Participant trace mismatch",
        )
        actual = audit.read(directory / "verifier/grade.json")
        direct = audit.read(ref / "evidence/grade.json")
        grade = {k: v for k, v in actual.items() if k != "artifacts"}
        require(
            grade == {k: v for k, v in direct.items() if k != "artifacts"}
            and grade["submitted_sha256"] == files
            and grade["passed"] is (policy == "global"),
            "Verifier disagreement",
        )
        require(
            record["verifier_result"]["rewards"]["reward"]
            == float((directory / "verifier/reward.txt").read_text())
            == int(grade["passed"]),
            "Reward",
        )
        found[policy] = dict(
            trace=trace,
            grade_sha256=digest(grade),
            status=grade["status"],
            failed=grade["failed"],
            total_cents=grade["purchase"]["total_cents"],
            probes=grade["measurements"],
            agent_ms=audit.interval(record["agent_execution"]),
            total_ms=audit.interval(record),
            checksum=record["task_checksum"],
        )
    require(
        found.keys() == CONTROL.keys() and len({r["checksum"] for r in found.values()}) == 1,
        "Missing or unmatched participant",
    )
    return dict(
        protocol="copperloop-public-production-1",
        models=0,
        work_orders=1,
        program_sha256=version,
        participant_sha256=digest(participants),
        task_digest=task_digest,
        trials=found,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for field in ("public", "private", "jobs", "study"):
        parser.add_argument(field, type=Path)
    parser.add_argument("--out", required=True, type=Path)
    args = parser.parse_args()
    result = check(args.public, args.private, args.jobs, args.study)
    write_json(args.out, result)
    print(json.dumps({key: r["status"] for key, r in result["trials"].items()}))
