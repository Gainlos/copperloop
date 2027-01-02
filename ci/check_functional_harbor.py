"""Compare fresh Harbor control pairs with direct CLI evidence."""

import argparse
import json
from pathlib import Path

from copperloop.functional.grade import write_json
from copperloop.harbor import ARTIFACTS, EXPORTS, STRESS
from copperloop.sense.validation import plan


def read(path):
    return json.loads(path.read_bytes())


def require(truth, description):
    if not truth:
        raise ValueError(description)


def direct(track, key, agent, folders, study):
    arm = "unchanged" if agent == "nop" else "joint" if track == "assembly" else "robust"
    if track in ("expansion", "replacement"):
        trial = "unchanged" if agent == "nop" else "joint"
        return read(folders[track] / trial / "evidence/grade.json")
    if track == "firmware":
        board, code = ("blank", "constant") if agent == "nop" else ("joint", "persistent")
        return read(folders[track] / board / code / "evidence" / "grade.json")
    if track == "design":
        arm = "blank" if agent == "nop" else "joint"
    if track in ("receivers", "indicator") and agent == "oracle":
        arm = "joint"
    if track == "sense":
        (case,) = [r for r in study["cases"] if r["task"] == key and arm in r["reasons"]]
        return read(folders[track] / "cases" / case["id"] / "evidence" / "grade.json")
    source = "stress" if track == "design" and key == STRESS.key else track
    return read(folders[source] / key / arm / "evidence" / "grade.json")


def compare(trial, expected, track, key, agent):
    record = read(trial / "result.json")
    require(record["verifier_environment_mode"] == "separate", "Shared verifier")
    require(record["exception_info"] is None and record["reward_valid"] is True, "Failed trial")
    reward = record["verifier_result"]["rewards"]["reward"]
    require(
        float((trial / "verifier/reward.txt").read_text()) == reward == int(agent == "oracle"),
        "Reward",
    )
    actual = read(trial / "verifier/grade.json")
    require(actual["passed"] is bool(reward) and actual["task"] == key, "Grade")
    # Dates, platform-specific saved artifacts and run directory hashes may differ.
    fields = ["protocol", "task", "passed", "status", "submitted_sha256", "engines"]
    if track == "firmware":
        fields = ["protocol", "task", "passed", "status", "hardware", "program_sha256", "words"]
        if agent == "oracle":
            fields += ["behavior"]
            require(
                expected["artifacts"]["events.json"] == actual["artifacts"]["events.json"],
                "Controller trace",
            )
        else:
            require(
                "behavior" not in actual and not actual["hardware"]["passed"],
                "Missing hardware gate",
            )
    elif track == "replacement":
        fields += [
            "physical",
            "purchase",
            "requirements_sha256",
            "failed",
            "conflicts",
            "boards",
            "measurements",
        ]
    elif track == "expansion":
        fields += ["physical", "electrical", "purchase", "requirements_sha256"]
    elif track == "indicator":
        fields += ["project_sha256", "physical", "electrical"]
    elif track == "design":
        fields += ["gates", "quality", "electrical", "physical"]
    elif track == "receivers":
        fields += [
            "gates",
            "measurements",
            "physical",
            "project_sha256",
            "edit_count",
            "distinct_labels",
            "worst_margin",
        ]
    elif track == "assembly":
        fields += [
            "gates",
            "drc",
            "erc",
            "parity",
            "purchase",
            "electrical",
            "mismatched_pins",
            "mismatched_references",
        ]
    else:
        fields += ["measurements", "worst_margin", "nominal_passed", "devices"]
        fields += ["drc"] if track == "circuit" else ["physical", "edit_count", "project_sha256"]
    for field in fields:
        require(expected[field] == actual[field], f"{track}-{key}/{agent} changed {field}")
    if track == "firmware":
        return dict(
            track=track,
            case=key,
            agent=agent,
            task_checksum=record["task_checksum"],
            reward=reward,
            status=actual["status"],
            measurements=0,
            controller_ticks=actual.get("behavior", {}).get("ticks", 0),
        )
    if track in ("expansion", "replacement"):
        return dict(
            track=track,
            case=key,
            agent=agent,
            task_checksum=record["task_checksum"],
            reward=reward,
            status=actual["status"],
            measurements=actual["measurements"]
            if track == "replacement"
            else (actual["electrical"] or {}).get("probes", 0),
        )
    if track == "indicator" and agent == "nop":
        require(
            actual["electrical"] is None and actual["status"] == "missing_feature",
            "Unchanged state",
        )
        samples = []
    elif track == "design" and agent == "nop":
        require(
            actual["electrical"] is None and actual["status"] == "physical_failure",
            "Blank design was measured",
        )
        samples = []
    else:
        samples = actual.get("electrical", actual)["measurements"]
        require(len(samples) > 0, "Empty measurements")
    return dict(
        track=track,
        case=key,
        agent=agent,
        task_checksum=record["task_checksum"],
        reward=reward,
        status=actual["status"],
        measurements=len(samples),
    )


def verify(jobs, folders):
    require(bool(folders), "Provide at least one direct control archive")
    study = plan() if "sense" in folders else None
    expected = {
        (track, key, a)
        for track, tasks in EXPORTS.items()
        for key in tasks
        if ("stress" if track == "design" and key == STRESS.key else track) in folders
        for a in ("nop", "oracle")
    }
    records = []
    checksums = {}
    for path in sorted(jobs.glob("*/*/result.json")):
        trial = read(path)
        label = trial["task_name"].removeprefix("copperloop/")
        track, key = label.split("-")
        key = key.upper()
        agent = trial["agent_info"]["name"]
        identifier = track, key, agent
        require(identifier in expected, "Unexpected or duplicate trial")
        expected.remove(identifier)
        ref = direct(track, key, agent, folders, study)
        result = compare(path.parent, ref, track, key, agent)
        checksum = result["task_checksum"]
        require(checksums.setdefault(label, checksum) == checksum, "Agent inputs differ")
        records.append(result)
    require(not expected, f"Missing trials {sorted(expected)}")
    return dict(
        protocol="copperloop-harbor-controls-1",
        verifier_environment_mode="separate",
        trials=sorted(records, key=lambda r: (r["track"], r["case"], r["agent"])),
        measurements=sum(row["measurements"] for row in records),
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("jobs", type=Path)
    for field in (*ARTIFACTS, "stress", "out"):
        parser.add_argument("--" + field, type=Path, required=field == "out")
    args = parser.parse_args()
    result = verify(
        args.jobs, {key: getattr(args, key) for key in (*ARTIFACTS, "stress") if getattr(args, key)}
    )
    write_json(args.out, result)
    ticks = sum(r.get("controller_ticks", 0) for r in result["trials"])
    print(
        f"{len(result['trials'])} separate-verifier trials match CLI evidence, {result['measurements']} samples, {ticks} controller ticks"
    )


if __name__ == "__main__":
    main()
