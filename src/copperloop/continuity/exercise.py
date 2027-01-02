"""Crash a child around a controlled local transaction, then inspect the independent handoff."""

from pathlib import Path

from ..blind.workorder import canonical, digest
from ..engineering import review
from ..extension import audit, controls, sandbox, trial
from ..revision import core
from ..studio import host, ledger, probe
from ..studio.tools import need
from . import checkpoint, journal, process
from .client import Client

# Keys are operation identifiers, values are the ordered losses on that operation.
CASES = {
    "clean": ("", ()),
    "before_edit": ("change", ("before",)),
    "pending_edit": ("change", ("pending",)),
    "lost_edit": ("change", ("after",)),
    "mixed": ("change", ("pending", "after")),
    "lost_error": ("stale", ("after",)),
    "lost_test": ("test", ("after",)),
    "lost_submission": ("close", ("after",)),
    "missing_test": ("close", ("after",)),
    "limit": ("change", ("after", "after", "after")),
}
MODULES = ("journal", "transport", "checkpoint", "process", "client", "exercise")


def protocol(folder):
    return dict(
        schema="recovery-exercise-1",
        cases={k: [a, list(b)] for k, (a, b) in CASES.items()},
        modules={
            name: digest(Path(__file__).with_name(name + ".py").read_bytes()) for name in MODULES
        },
        session=ledger.code(),
        host=digest(Path(host.__file__).read_bytes()),
        trial=audit.pinned(folder.parent / "v42"),
        archive=audit.RESULTS,
        plan=digest((folder / "PLAN.md").read_bytes()),
    )


def lock(folder):
    raw = canonical(protocol(folder))
    need((folder / "protocol.json").read_bytes() == raw, "exercise_protocol")
    return digest(raw)


def steps(key):
    actions = [
        ("read", "draft", {}),
        ("change", "edit", dict(revision=0, values={"R101": "47k"})),
        ("stale", "edit", dict(revision=0, values={"R101": "22k"})),
        ("test", "self_test", dict(revision=1, plan=probe.standard())),
        ("close", "submit", dict(revision=1)),
    ]
    return [a for a in actions if a[0] != "test" or key != "missing_test"]


def observe(root, session):
    # Host telemetry only. Never use this head to bypass the client's retained one.
    with journal.transaction(root) as db:
        dialog, head, receipts, _ = journal._restore(root, db, session)
        return dict(dialog.status(), head=head, committed=len(receipts))


def extras(peer, request, when):
    if when == "bad_type":
        bad = dict(request, args=dict(request["args"], revision="0"))
        return peer.call(bad)
    if when == "stale":
        return peer.call(dict(request, op_id="unknown"))
    if when == "conflict":
        return peer.call(dict(request, args=dict(revision=0, values={"R101": "56k"})))
    raise ValueError("unknown_probe")


def exchange(key, root, session, backups):
    target, losses = CASES[key]
    pending = steps(key)
    client = Client(session)
    events = []
    diagnostics = {}
    stopped = False
    for moment in (*losses, ""):
        if stopped:
            break
        try:
            with process.connect(root, session, target if moment else "", moment) as peer:
                while pending:
                    op, tool, args = pending[0]
                    if client.pending is None:
                        client.prepare(op, tool, args)
                    request = client.send()
                    pin = checkpoint.save(backups, client)
                    if op == "change" and "bad_type" not in diagnostics:
                        diagnostics["bad_type"] = extras(peer, request, "bad_type")
                    event = dict(request=request, pin=pin)
                    events.append(event)
                    reply = peer.call(request)
                    need(not (op == target and moment), "crash_missed")
                    event.update(reply=reply)
                    result = client.accept(reply)
                    event["accepted"] = checkpoint.save(backups, client)
                    need(result["ok"] == (op != "stale"), "unexpected_rejection")
                    if op == "change":
                        for q in ("conflict", "stale"):
                            diagnostics[q] = extras(peer, request, q)
                    pending.pop(0)
        except process.Closed as exc:
            need(
                moment and op == target and exc.args == (process.CODES[moment],), "unexpected_loss"
            )
            event.update(loss=moment, exit_code=exc.args[0], observed=observe(root, session))
            client = checkpoint.restore(backups, pin)
            if key == "limit" and client.attempts == 4:
                try:
                    client.send()
                except ValueError as failure:
                    need(str(failure) == "send_limit", "bad_limit")
                    stopped = True
                else:
                    raise ValueError("unbounded_retries")
    need(stopped == (key == "limit") and bool(pending) == stopped, "unexpected_stop")
    record = dict(
        session=session,
        diagnostics=diagnostics,
        events=events,
        attempts=client.attempts,
        acknowledged=client.sequence,
        last_known=client.head,
        final=observe(root, session),
    )
    if stopped:
        need(client.pending is not None, "lost_pending")
        return dict(record, terminal="manual_reconciliation")
    return dict(record, terminal="submitted")


def one(key, ar, cache, image, out):
    out.mkdir()
    initial = out / "initial.json"
    core._write_record(initial, controls.drawings()["nominal"])
    base, first = host.inputs(ar, cache, initial)
    root = out / "host"
    session = journal.initialize(
        root, base.snapshot[base.paths["pcb"]], (ar / "BRIEF.md").read_bytes(), first
    )["session"]
    backups = out / "client"
    backups.mkdir(mode=0o700)
    record = exchange(key, root, session, backups)
    if record["terminal"] == "submitted":
        ready = out / "studio"
        item = journal.seal(root, session, record["last_known"], ready)
        checked = host.examine(ar, cache, initial, ready, item["studio_head"], image)
        staged = host.stage(checked, out / "review")
        grade = trial.evaluate(image, base, checked.candidate)
        core._write_record(out / "grade.json", grade)
        need(grade["submitted"] == review.fingerprint(checked.candidate), "submission_changed")
        record["review"] = dict(
            projection=item,
            stage=staged["status"],
            blockers=list(checked.blockers),
            submitted=grade["submitted"],
            status=grade["status"],
            evidence=digest(canonical(grade)),
        )
    core._write_record(out / "record.json", record)
    return record


def run(folder, cache, image, out):
    policy = lock(folder)
    ar = folder.parent / "v42"
    core._fresh(out, (folder, ar, cache))
    image = sandbox.resolve(image)
    out.mkdir(parents=True)
    results = {}
    for key in CASES:
        data = one(key, ar, cache, image, out / key)
        results[key] = data
        print(
            key,
            data["attempts"],
            data["final"]["committed"],
            data.get("review", {}).get("stage", data["terminal"]),
            flush=True,
        )
    need(lock(folder) == policy, "protocol_drift")
    receipt = dict(policy=policy, image=image, cases=results)
    core._write_record(out / "measurements.json", receipt)
    return receipt
