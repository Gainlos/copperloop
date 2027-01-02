"""Regrade each distinct exported object using the development backends."""

from pathlib import Path
from time import monotonic

from ..blind.workorder import canonical, digest, parse
from ..engineering import audit as scoring
from ..engineering import exercise, native, review
from ..functional.grade import engines
from ..intake.cohort import sha
from ..replacement import assembly
from ..replacement import audit as lot_audit
from ..replacement import grade as lots
from ..revision import core
from ..suite.pack import require
from . import session


def validate(folder, closed):
    inputs = closed["inputs"]
    protocol = canonical(session.reference(folder, inputs))
    require(
        (folder / "protocol.json").read_bytes() == protocol
        and closed["protocol"] == digest(protocol),
        "different_policy",
    )
    require(set(closed["trials"]) == set(inputs["drafts"]), "draft_roster")
    durations = inputs["replacement_search_seconds"]
    require(
        set(durations) == set(exercise.DRAFTS)
        and all(scoring.seconds(t) for t in durations.values()),
        "search_duration",
    )
    identities = set()
    for key, identity in inputs["drafts"].items():
        task, _ = key.split("/")
        trial = closed["trials"][key]
        report = trial["diagnostic"]
        require(sha(identity) and trial["draft"] == task + "/" + identity, "draft_identity")
        identities.add(trial["draft"])
        require(
            report["task"] == task
            and report["kit_sha256"] == review.EXPORTS[task]
            and report["draft_sha256"] == identity
            and report["contract_sha256"] == digest(canonical(session.repair.contract())),
            "participant_identity",
        )
        require(
            report["issues"] == report["before"]["issues"]
            and scoring.seconds(trial["local_seconds"]),
            "diagnostic",
        )
        status = report["status"]
        require(
            status in ("proposed", "manual", "unchanged")
            and (status == "unchanged") == (report["before"]["status"] == "clean"),
            "action_status",
        )
        attempts = int(report["attempt_sha256"] is not None)
        require(
            attempts == report["cost"]["candidate_checks"]
            and (not attempts or sha(report["attempt_sha256"])),
            "attempt_identity",
        )
        arms = trial["arms"]
        require(arms.keys() == {"replace", "local"} and arms["replace"] is not None, "matched_arms")
        if status == "proposed":
            require(
                arms["local"] is not None
                and sha(report["candidate_sha256"])
                and report["candidate_sha256"] == report["attempt_sha256"]
                and report["after"]["status"] == "clean",
                "proposal_required",
            )
        else:
            require(
                arms["local"] is None and report["candidate_sha256"] is None, "proposal_forbidden"
            )
        for label, arm in arms.items():
            if arm is None:
                continue
            what = (
                report["candidate_sha256"]
                if label == "local"
                else inputs["drafts"][task + "/complete"]
            )
            require(arm["proposal"] == task + "/" + what, "proposal_identity")
            identities.add(arm["proposal"])
            rec = arm["receipt"]
            if label == "local":
                require(
                    rec["after"] == exercise.public_check(report["after"])
                    and rec["proposed_project"] == report["checked_project_sha256"],
                    "different_recheck",
                )
            require(
                rec["before"] == exercise.public_check(report["before"])
                and rec["previous_project"] == report["draft_project_sha256"]
                and rec["context"] == report["diagnostic_context_sha256"],
                "different_draft",
            )
            require(
                sha(rec["previous_project"])
                and sha(rec["proposed_project"])
                and scoring.seconds(rec["review_seconds"]),
                "review_fields",
            )
            accepted = rec["decision"] == "adopted"
            require(
                rec["decision"] in ("adopted", "blocked")
                and rec["selected_project"]
                == rec["proposed_project" if accepted else "previous_project"],
                "adoption_receipt",
            )
            if accepted:
                require(
                    rec["after"]["status"] == "clean"
                    and rec["previous_project"] != rec["proposed_project"]
                    and scoring.seconds(rec["restore_seconds"]),
                    "unsafe_adoption",
                )
            else:
                require(rec["restore_seconds"] is None, "unexpected_revert")
    return identities


def check_files(folder, submitted):
    raw = (submitted / "closure.json").read_bytes()
    closed = parse(raw)
    ids = validate(folder, closed)
    for key in ids:
        task, identity = key.split("/")
        data = review.files(submitted / key)
        require(
            set(data) == review.SUBMISSION[task] and review.fingerprint(data) == identity,
            "changed_submission",
        )
    return closed, sorted(ids)


def contract(closed):
    dependencies = [Path(__file__), Path(native.__file__), Path(scoring.__file__)]
    root = Path(__file__).resolve().parents[1]
    for name in ("expansion", "replacement"):
        dependencies.extend(sorted((root / name).glob("*.py")))
    return dict(
        protocol=closed["protocol"],
        closure=digest(canonical(closed)),
        engine={
            p.resolve().relative_to(root).as_posix(): digest(p.read_bytes()) for p in dependencies
        },
    )


def compare_verdict(report, expected):
    """Keep every failure occurrence and ignore only presentation order."""
    for item in (report, expected):
        require(
            isinstance(item["failed"], list) and all(type(x) is str for x in item["failed"]),
            "failure_list",
        )
    require(
        sorted(report["failed"]) == sorted(expected["failed"])
        and all(report[k] == v for k, v in expected.items() if k != "failed"),
        "lot_verdict_drift",
    )


def replacement(source, out, demos, prepared):
    assignment, submitted = assembly.read(source)
    out.mkdir()
    folder = out / "evidence"
    report = lots.evaluate(demos, source, folder, prepared=prepared)
    if report["status"] == "runtime_error":
        return {"issue": "runtime_error"}
    require(submitted == report["submitted_sha256"], "csv_drift")
    records = {}
    for key, choice in assignment.items():
        state = lots.inspect(key, prepared, folder / key, replay=True)
        require(state == report["physical"][key], "physical_drift")
        currents = lot_audit.measurements(key, choice, folder / key, state["pads"])
        records[key] = dict(**state, values=currents)
    payload = dict(
        input={k: v.decode("ascii") for k, v in review.files(source).items()}, record=records
    )
    expected = native.read_lots(payload)
    compare_verdict(report, expected)
    return payload


def run(folder, submitted, out, demos):
    closed, ids = check_files(folder, submitted)
    identity = contract(closed)
    core._fresh(out, (submitted, folder, demos))
    out.mkdir(parents=True)
    core._write_record(out / "lock.json", identity)
    versions = engines()
    records = {}
    prepared = None
    for key in ids:
        task, name = key.split("/")
        print("Independent replay", task, name[:12], flush=True)
        dest = out / key
        dest.parent.mkdir(exist_ok=True)
        if task == "K01" and prepared is None:
            prepared = lots.prepare(demos, out / "initial")
        start = monotonic()
        result = (
            native.supply(submitted / key, dest)
            if task == "P01"
            else replacement(submitted / key, dest, demos, prepared)
        )
        records[key] = dict(data=result, native_seconds=round(monotonic() - start, 3))
        core._write_record(dest.with_suffix(".json"), records[key])
    require(
        check_files(folder, submitted) == (closed, ids) and contract(closed) == identity,
        "changed_session",
    )
    measurements = dict(engines=versions, lock=digest(canonical(identity)), records=records)
    core._write_record(out / "measurements.json", measurements)
    return measurements
