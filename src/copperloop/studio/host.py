"""Host-only change review. Physical preflight, explicit approval and fresh-copy restore."""

from pathlib import Path

from ..blind.workorder import canonical, digest
from ..engineering import review
from ..extension import audit, package, sandbox, trial
from ..revision import core
from . import ledger, probe
from .tools import fingerprint, need

TASK = "SNS07-MON"


def inputs(archive, cache, initial):
    audit.pinned(archive)
    base = trial.original(archive, cache)
    first = None
    if initial is not None:
        first = ledger.request(ledger.load(initial))
        need(type(first) is dict, "initial_design")
        package.decode(canonical(first))
    return base, first


def start(archive, cache, initial, root):
    base, first = inputs(archive, cache, initial)
    return ledger.initialize(
        root,
        base.snapshot[base.paths["pcb"]],
        (archive / "BRIEF.md").read_bytes(),
        first,
        (cache, archive),
    )


def diff(original, candidate, first, design):
    def group(plan):
        return {p["ref"]: p for p in plan["parts"]} if plan else {}

    def tracks(plan):
        return plan["tracks"] if plan else []

    prev, new = group(first), group(design)
    refs = sorted(prev.keys() | new.keys())
    return dict(
        files=sorted(
            name
            for name in original.keys() | candidate.keys()
            if original.get(name) != candidate.get(name)
        ),
        components={
            name: dict(before=prev.get(name), after=new.get(name))
            for name in refs
            if prev.get(name) != new.get(name)
        },
        routing=None
        if tracks(first) == tracks(design)
        else dict(before=tracks(first), after=tracks(design)),
        order=candidate[package.ORDER].decode(),
    )


def preflight(base, candidate, image, proposal):
    report = probe.run(proposal, probe.standard())
    pcb = sandbox.invoke(image, base, candidate, mode="physical")
    require_matches = package.verify(base, candidate)
    status = pcb.get("status")
    if status == "unresolved":
        return dict(status="issues", electrical=report, physical=pcb)
    need(
        status in {"physical_only", "physical_failure"}
        and pcb["receipt"] == require_matches
        and "electrical" not in pcb,
        "wrong_preflight",
    )
    native = pcb["physical"]["checks"]
    if status == "physical_only":
        need(
            set(native)
            == {"native", "linked", "original", "count", "scope", "wiring", "components", "order"}
            and all(v is True for v in native.values()),
            "incomplete_preflight",
        )
    clean = report["passed"] is True and status == "physical_only"
    return dict(status="clean" if clean else "issues", electrical=report, physical=pcb)


def examine(archive, cache, initial, root, head, image):
    dialog, seed, _, events = ledger.open_session(root, head)
    need(dialog.state == "submitted", "submission_required")
    base, first = inputs(archive, cache, initial)
    need(fingerprint(first) == fingerprint(seed), "stale_draft")
    design = dialog.design
    original = base.snapshot if first is None else package.compile_change(base, canonical(first))
    candidate = package.compile_change(base, canonical(design))
    old = probe.run(first, probe.standard()) if first is not None else None
    before = dict(
        status="clean" if old and old["passed"] else "issues",
        electrical=old,
        native_checked=False,
        port_present=first is not None,
    )
    image = sandbox.resolve(image)
    after = preflight(base, candidate, image, design)
    blockers = []
    if not dialog.latest or not dialog.latest["passed"]:
        blockers.append("complete_self_test_required")
    if after["physical"]["status"] == "unresolved":
        blockers.append("preflight_unresolved")
    context = dict(
        session=head,
        trial=trial.lock(archive),
        image=image,
        host=digest(Path(__file__).read_bytes()),
        source=base.source(),
        calls=len(events),
        latest_test=dialog.latest,
        revision=dialog.revision,
        official_grade=False,
    )
    current, updated = inputs(archive, cache, initial)
    need(
        current.source() == base.source() and fingerprint(updated) == fingerprint(first),
        "live_input_drift",
    )
    ledger.open_session(root, head)
    return core.Review(
        task=TASK,
        policy=digest(canonical(ledger.code())),
        original=original,
        candidate=candidate,
        context=context,
        before=before,
        after=after,
        changes=diff(original, candidate, first, design),
        blockers=tuple(blockers),
        protected=(root, archive, cache),
    )


def stage(reviewed, run, ttl=900):
    result = core.stage(reviewed, run, ttl_seconds=ttl)
    physical = reviewed.after["physical"]
    return dict(
        result,
        changes=reviewed.changes,
        electrical=reviewed.after["electrical"]["status"],
        physical=physical["status"],
        official_grade=False,
    )


def decide(reviewed, run, out, approval, accept):
    # A rejection is still bound to the exact change the reviewer saw.
    core._load(run, approval)
    return core.decide(reviewed, run, out, approval=approval if accept else None)


def revert(run, out, approval, protected=()):
    core._fresh(out, protected)
    proposal, _ = core._load(run, approval)
    need(proposal["task"] == TASK, "wrong_task")
    return core.revert(run, out, approval=approval)


def deliver_for_test(base, dialog, out):
    """Unattended evaluation always takes the submitted candidate, never an approval."""
    need(dialog.state == "submitted", "submission_required")
    receipt = package.publish(base, canonical(dialog.design), out)
    return dict(receipt, fingerprint=review.fingerprint(review.files(out)), approved=False)
