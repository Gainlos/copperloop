"""One committed receipt per request. Only replayable, draft-local actions are allowed."""

import sqlite3
import stat
from contextlib import contextmanager
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..revision import core
from ..studio import ledger, tools
from ..studio.tools import need
from . import transport

DB = "operations.sqlite3"
SCHEMA = """CREATE TABLE operations(
 seq INTEGER PRIMARY KEY CHECK(seq BETWEEN 1 AND 32),
 op_id TEXT UNIQUE NOT NULL,
 request BLOB NOT NULL,
 receipt BLOB NOT NULL
) STRICT"""


def identity(seed):
    return digest(
        canonical(
            dict(
                seed=seed,
                protocol="continuity-1",
                modules={
                    name: digest(Path(__file__).with_name(name + ".py").read_bytes())
                    for name in ("journal", "transport")
                },
            )
        )
    )


def initialize(root, pcb, brief, initial=None, protected=()):
    core._fresh(root, protected)
    root.mkdir(mode=0o700, parents=True)
    start = ledger.initialize(root / "seed", pcb, brief, initial)
    session = identity(start.pop("head"))
    with transaction(root, create=True) as db:
        db.execute(SCHEMA)
    return dict(start, session=session, head=session, sequence=0)


@contextmanager
def transaction(root, *, create=False):
    path = root / DB
    need(root.is_dir() and not root.is_symlink(), "journal_root")
    if create:
        with path.open("xb"):
            pass
    names = {p.name for p in root.iterdir()}
    need({"seed", DB} <= names <= {"seed", DB, DB + "-journal"}, "journal_layout")
    for f in (path, root / (DB + "-journal")):
        need(not f.is_symlink(), "journal_link")
        try:
            info = f.lstat()
        except FileNotFoundError:
            need(f != path, "missing_ledger")
            continue
        need(
            stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and info.st_size <= 32 * 1024 * 1024,
            "journal_file",
        )
    db = sqlite3.connect(
        path.resolve().as_uri() + "?mode=rw", uri=True, isolation_level=None, timeout=10
    )
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA synchronous=FULL")
        need(db.execute("PRAGMA journal_mode").fetchone() == ("delete",), "journal_mode")
        db.execute("BEGIN IMMEDIATE")
        if not create:
            need(
                db.execute("SELECT sql FROM sqlite_schema WHERE sql IS NOT NULL").fetchall()
                == [(SCHEMA,)],
                "journal_schema",
            )
        yield db
        db.commit()
    except BaseException:
        db.rollback()
        raise
    finally:
        db.close()


def issue(request, seq, result):
    base = dict(
        session=request["session"],
        op_id=request["op_id"],
        previous=request["previous"],
        request_sha256=digest(canonical(request)),
        sequence=seq,
        response=result,
    )
    return dict(base, head=digest(canonical(base)))


def _restore(root, db, session):
    dialog, _, seed, events = ledger.open_session(root / "seed")
    need(not events and session == identity(seed), "wrong_session")
    head = session
    receipts = {}
    query = "SELECT seq,op_id,request,receipt FROM operations ORDER BY seq"
    for seq, op, raw, receipt in db.execute(query):
        need(
            type(raw) is bytes
            and type(receipt) is bytes
            and seq == len(receipts) + 1
            and seq <= tools.MAX,
            "sequence_drift",
        )
        request = transport.validate(ledger.request(raw))
        need(
            canonical(request) == raw
            and request["op_id"] == op
            and op not in receipts
            and request["previous"] == head
            and request["session"] == session
            and dialog.state == "editing",
            "operation_drift",
        )
        result = dialog.call(request["tool"], request["args"])
        entry = issue(request, seq, result)
        need(canonical(entry) == receipt, "receipt_drift")
        receipts[op] = (request, entry)
        head = entry["head"]
    return dialog, head, receipts, seed


def dispatch(root, session, raw):
    request = transport.validate(raw)
    if request["session"] != session:
        return dict(error="wrong_session")
    with transaction(root) as db:
        dialog, head, receipts, _ = _restore(root, db, session)
        op = request["op_id"]
        if op in receipts:
            saved, entry = receipts[op]
            if canonical(saved) != canonical(request):
                return dict(error="operation_conflict")
            if entry["head"] != head:
                return dict(error="receipt_superseded")
            return entry
        if request["previous"] != head:
            return dict(error="stale_head")
        if dialog.state != "editing":
            return dict(error="already_submitted")
        if not dialog.remaining:
            return dict(error="budget_exhausted")
        result = dialog.call(request["tool"], request["args"])
        entry = issue(request, len(receipts) + 1, result)
        db.execute(
            "INSERT INTO operations VALUES(?,?,?,?)",
            (entry["sequence"], op, canonical(request), canonical(entry)),
        )
        return entry


def status(root, session, expected):
    with transaction(root) as db:
        dialog, head, receipts, _ = _restore(root, db, session)
        need(head == expected, "stale_head")
        return dict(dialog.status(), session=session, head=head, sequence=len(receipts))


def seal(root, session, expected, out, protected=()):
    """Produce a checked copy for the existing independent host. Never approve it."""
    core._fresh(out, (root, *protected))
    with transaction(root) as db:
        dialog, head, receipts, seed = _restore(root, db, session)
        need(head == expected, "stale_head")
        need(dialog.state == "submitted", "submission_required")
        source = root / "seed"
        meta = ledger.load(source / "start.json")
        need(digest(meta) == seed, "seed_drift")
        inputs = {p.name: ledger.load(p, 512 * 1024) for p in (source / "input").iterdir()}
        out.mkdir(mode=0o700, parents=True)
        core._write_snapshot(out / "input", inputs)
        core._write_record(out / "start.json", ledger.request(meta))
        (out / "calls").mkdir()
        current = seed
        for request, entry in receipts.values():
            event = dict(
                previous=current,
                call=dict(tool=request["tool"], args=request["args"]),
                response=digest(canonical(entry["response"])),
            )
            core._write_record(out / "calls" / ledger.filename(entry["sequence"]), event)
            current = digest(canonical(event))
        restored, _, _, events = ledger.open_session(out, current)
        need(
            len(events) == len(receipts)
            and restored.state == "submitted"
            and canonical(restored.design) == canonical(dialog.design),
            "projection_drift",
        )
        return dict(
            session=session, head=head, studio_head=current, calls=len(events), approved=False
        )
