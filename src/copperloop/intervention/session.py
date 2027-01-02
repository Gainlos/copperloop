"""Prepare matched public drafts. Materialize actual submissions and verified approval receipts."""

from pathlib import Path
from tempfile import TemporaryDirectory
from time import monotonic

from .. import repair
from ..blind.workorder import canonical, digest, parse
from ..engineering import exercise, review
from ..revision import core
from ..suite.pack import require
from . import drafts

ARMS = ("original", "replace", "local")


def commitments():
    root = Path(__file__).parent
    return dict(
        schema="copperloop-intervention-1",
        roster=drafts.ROSTER,
        arms=ARMS,
        source={k: digest((root / k).read_bytes()) for k in ("drafts.py", "session.py")},
        public=exercise.contract(),
        policy=repair.contract(),
    )


def prepare(kits, previous, out):
    """Match submitted bytes to the old closure. No older grades are read."""
    historical = parse((previous / "closure.json").read_bytes())
    require(canonical(historical["plan"]) == canonical(exercise.contract()), "parent_work_orders")
    core._fresh(out, (kits, previous))
    out.mkdir(parents=True)
    entries = {}
    times = {}
    for task, names in drafts.ROSTER.items():
        folder = kits / task
        require(review.kit(folder)[0] == task, "kit_mismatch")
        times[task] = exercise.design_inputs(folder, out)
        base = review.files(out / task / "complete")
        for name in names:
            location = out / task / name
            key = f"{task}/{name}"
            if name in drafts.EXTRA[task]:
                core._write_snapshot(location, drafts.stress(task, name, base))
            identity = review.fingerprint(review.files(location))
            if name in exercise.DRAFTS[task]:
                require(historical["inputs"][key]["input_sha256"] == identity, "legacy_bytes")
            entries[key] = identity
    require(len(set(entries.values())) == len(entries), "duplicate_drafts")
    data = dict(drafts=entries, replacement_search_seconds=times)
    core._write_record(out / "inputs.json", data)
    return data


def reference(folder, inputs):
    parent = folder.parent / "v37"
    baseline = parse((parent / "closure.json").read_bytes())
    names = {f"{task}/{name}" for task, names in drafts.ROSTER.items() for name in names}
    require(
        set(inputs["drafts"]) == names
        and all(inputs["drafts"][k] == r["input_sha256"] for k, r in baseline["inputs"].items()),
        "mismatched_starts",
    )
    return dict(
        contract=commitments(),
        parent=digest((parent / "closure.json").read_bytes()),
        plan=digest((folder / "PLAN.md").read_bytes()),
        inputs=digest(canonical(inputs["drafts"])),
    )


def check_inputs(folder, starts):
    data = parse((starts / "inputs.json").read_bytes())
    locked = (folder / "protocol.json").read_bytes()
    require(locked == canonical(reference(folder, data)), "intervention_changed")
    for key, identity in data["drafts"].items():
        task, name = key.split("/")
        files = review.files(starts / key)
        require(review.fingerprint(files) == identity, "draft_bytes")
        if name in drafts.EXTRA[task]:
            require(
                files == drafts.stress(task, name, review.files(starts / task / "complete")),
                "stress_bytes",
            )
    return data, digest(locked)


def approve(kit, draft, proposal):
    start = monotonic()
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        run, accepted, restore = root / "decision", root / "accepted", root / "restored"
        first = review.review(kit, draft, proposal)
        token = core.stage(first, run)["approval_sha256"]
        receipt = core.decide(review.review(kit, draft, proposal), run, accepted, approval=token)
        elapsed = round(monotonic() - start, 3)
        adopted = receipt["status"] == "adopted"
        require(receipt["status"] in ("adopted", "blocked"), "unexpected_decision")
        selected = first.candidate if adopted else first.original
        require(
            review.files(accepted) == selected
            and review.fingerprint(selected) == receipt["export_sha256"],
            "wrong_export",
        )
        rollback = None
        if adopted:
            clock = monotonic()
            core.revert(run, restore, approval=token)
            rollback = round(monotonic() - clock, 3)
            require(review.files(restore) == first.original, "restore_mismatch")
        return dict(
            before=exercise.public_check(first.before),
            after=exercise.public_check(first.after),
            context=digest(canonical(first.context)),
            previous_project=review.fingerprint(first.original),
            proposed_project=review.fingerprint(first.candidate),
            selected_project=receipt["export_sha256"],
            decision=receipt["status"],
            review_seconds=elapsed,
            restore_seconds=rollback,
        )


def store(out, task, raw):
    require(raw.keys() == review.SUBMISSION[task], "submission_names")
    name = task + "/" + review.fingerprint(raw)
    path = out / name
    if path.exists():
        require(review.files(path) == raw, "unexpected_submission")
    else:
        core._write_snapshot(path, raw)
    return name


def local(kit, draft, source):
    # The participant works on anonymous copies of only this kit and first draft.
    with TemporaryDirectory() as tmp:
        project, initial = Path(tmp) / "project", Path(tmp) / "input"
        core._write_snapshot(project, review.files(kit))
        core._write_snapshot(initial, source)
        start = monotonic()
        report, candidate = repair.plan(project, initial)
        seconds = round(monotonic() - start, 3)
        require(
            review.files(initial) == source and review.files(project) == review.files(kit),
            "participant_mutation",
        )
    require(report["draft_sha256"] == review.fingerprint(source), "wrong_first_draft")
    require((candidate is not None) == (report["status"] == "proposed"), "proposal_status")
    return report, candidate, seconds


def close(folder, kits, starts, out):
    inputs, protocol = check_inputs(folder, starts)
    core._fresh(out, (kits, starts, folder))
    out.mkdir(parents=True)
    trials = {}
    for task, names in drafts.ROSTER.items():
        kit = kits / task
        require(review.kit(kit)[0] == task, "unexpected_kit")
        for name in names:
            key = f"{task}/{name}"
            print("Draft", key, flush=True)
            source = review.files(starts / key)
            draft = store(out, task, source)
            report, candidate, seconds = local(kit, out / draft, source)
            record = dict(draft=draft, local_seconds=seconds, diagnostic=report, arms={})
            for arm, proposal in (
                ("replace", review.files(starts / task / "complete")),
                ("local", candidate),
            ):
                if proposal is None:
                    record["arms"][arm] = None
                    continue
                proposal_id = store(out, task, proposal)
                receipt = approve(kit, out / draft, out / proposal_id)
                require(
                    receipt["before"] == exercise.public_check(report["before"]),
                    "different_diagnostic",
                )
                record["arms"][arm] = dict(proposal=proposal_id, receipt=receipt)
            core._write_record(out / (task + "-" + name + ".json"), record)
            trials[key] = record
    require(check_inputs(folder, starts) == (inputs, protocol), "changed_starts")
    data = dict(inputs=inputs, protocol=protocol, trials=trials)
    core._write_record(out / "closure.json", data)
    return data
