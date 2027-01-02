"""The guest cannot stage, approve or restore. A human host works on new copies only."""

import asyncio

from ..blind.workorder import parse
from ..engineering import review
from ..fieldwork import archive as previous_study
from ..fieldwork import verification as physical
from ..lineage import runtime
from ..revision import core
from ..transferlab import complete, exporter, isolation, originals, qualification
from ..transferlab.contract import JOBS, need
from . import study, verification


def propose(args):
    folder, job = args.archive, args.job
    verification.pinned(folder)
    core._fresh(args.out, (folder, args.cache, args.draft))
    raw = review.files(args.draft)
    refs = originals.references(folder.parent)
    base = originals.load(refs, job.split("-")[0], args.cache)
    receipt = complete.verify(base, job, raw)
    old = exporter.decode(raw[exporter.DESIGN], job)
    guest = runtime.inspect(args.guest)
    image = isolation.resolve(args.image)
    args.out.mkdir(parents=True)
    core._write_record(
        args.out / "inputs.json",
        dict(
            job=job,
            policy=verification.POLICY,
            image=image,
            guest=guest,
            mode=args.mode,
            receipt=receipt,
        ),
    )
    record = study.scan(base, image, job, raw)
    core._write_record(args.out / "scan.json", record)
    row = asyncio.run(study.decide(base, job, guest, args.mode, old, record))
    core._write_record(args.out / "decision.json", row)
    if "trace" in row:
        need(row["trace"]["closed"], "cleanup_unconfirmed")
    summary = dict(approved=False, graded=False)
    if "issue" in row:
        return dict(summary, status="runtime_error", reason=row["issue"])
    decision = row["submission"]
    summary.update(
        action=decision["status"], reason=decision["reason"], queries=decision["queries"]
    )
    proposal = decision["channels"]
    if not proposal:
        return dict(summary, status="declined")
    changes = verification.changes(job, old, proposal, record["public"]["affected"])
    if args.mode == "revise":
        need(not changes["outside"] and not changes["values"], "unrelated_change")
    files = complete.compile_files(base, job, proposal)
    complete.verify(base, job, files)
    need(
        raw == review.files(args.draft)
        and base.source() == originals.load(refs, job.split("-")[0], args.cache).source()
        and verification.pinned(folder),
        "input_drift",
    )
    core._write_snapshot(args.out / "candidate", files)
    return dict(
        summary, status=decision["status"], changes=changes, fingerprint=review.fingerprint(files)
    )


def checked(refs, base, image, job, files, exceptions):
    receipt = complete.verify(base, job, files)
    proposal = exporter.decode(files[exporter.DESIGN], job)
    grade = qualification.evaluate(base, job, image, files)
    physical.verify_native(
        job,
        dict(submission=dict(channels=proposal), keepout=None),
        dict(native=grade, status=grade["status"]),
        refs,
        base.source(),
    )
    need(
        grade.get("receipt") == receipt
        and grade["status"] in {"pass", "physical_failure", "electrical_failure"},
        "incomplete_grade",
    )
    # Bind the full grade. Only the exact failed controls may choose another allowed endpoint.
    if grade["status"] == "physical_failure" and receipt["submitted"] in exceptions:
        row = grade["physical"]["after"]
        row["diagnostics"] = verification.diagnose(
            row["saved"], row["diagnostics"], exceptions[receipt["submitted"]]
        )
    return dict(status="clean" if grade["status"] == "pass" else "issues", grade=grade)


def inspection(args):
    folder, job = args.archive, args.job
    policy = verification.pinned(folder)
    refs = originals.references(folder.parent)
    base = originals.load(refs, job.split("-")[0], args.cache)
    first = review.files(args.draft)
    second = review.files(args.candidate)
    image = isolation.resolve(args.image)
    previous_study.load(folder.parent / "v51")
    previous = parse((folder.parent / "v51/measurements.json").read_bytes())
    legacy = parse((folder.parent / "v47/measurements.json").read_bytes())
    exceptions = {
        (legacy["cases"][key] if key.endswith("/open") else previous["grades"][key]["native"])[
            "submitted"
        ]: value
        for key, value in verification.allowed(folder, previous).items()
    }
    initial, final = [
        checked(refs, base, image, job, files, exceptions) for files in (first, second)
    ]
    need(
        review.files(args.draft) == first
        and review.files(args.candidate) == second
        and policy == verification.pinned(folder)
        and base.source() == originals.load(refs, job.split("-")[0], args.cache).source(),
        "input_drift",
    )
    old, new = [exporter.decode(files[exporter.DESIGN], job) for files in (first, second)]
    edits = verification.changes(job, old, new, range(len(JOBS[job])))
    edits.pop("outside")
    edits.update(
        before=old,
        after=new,
        bill=second[exporter.BOM].decode(),
        files=sorted(k for k in first if first[k] != second[k]),
    )
    return core.Review(
        task=job,
        policy=policy,
        original=first,
        candidate=second,
        context=dict(image=image, source=base.source()),
        before=initial,
        after=final,
        changes=edits,
        protected=(folder, args.cache, args.draft, args.candidate),
    )


def review_copy(args):
    if args.action == "revert":
        core._fresh(args.out, (args.archive, args.cache, args.run))
        proposal, _ = core._load(args.run, args.approval)
        need(
            proposal["policy"] == verification.pinned(args.archive) and proposal["task"] in JOBS,
            "wrong_review",
        )
        result = core.revert(args.run, args.out, approval=args.approval)
    else:
        core._fresh(args.out, (args.archive, args.cache, args.draft, args.candidate))
        if args.action == "decide":
            core._fresh(args.out, (args.run,))
            core._load(args.run, args.approval)
        fresh = inspection(args)
        if args.action == "stage":
            return dict(
                core.stage(fresh, args.out), changes=fresh.changes, production_approved=False
            )
        result = core.decide(fresh, args.run, args.out, approval=args.approval)
    need(review.fingerprint(review.files(args.out)) == result["export_sha256"], "copy_mismatch")
    return dict(result, production_approved=False)
