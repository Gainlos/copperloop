"""One trusted local database per order. Mutations and their replies commit together."""

import json
import os
import secrets
import sqlite3
from contextlib import closing, contextmanager
from pathlib import Path

from ..blind.workorder import canonical, digest
from ..dispatch import contract as c
from ..dispatch.study import catalog
from ..transferlab.contract import need

VALUES = dict(scope=("single", "both"), station=c.STATIONS, permit=("deny", "allow"))
OPEN = {"open", "draft", "inspected", "review", "blocked", "claimed"}
LIMIT = 10


def pin(obj):
    return digest(canonical(obj))


def sources():
    root = Path(__file__).resolve().parents[1]
    paths = [
        "orders/" + name + ".py"
        for name in ("transport", "ledger", "service", "delivery", "accept")
    ]
    paths += [
        "amendments/gate.py",
        "dispatch/contract.py",
        "dispatch/package.py",
        "dispatch/study.py",
        "transferlab/isolation.py",
        "engineering/review.py",
        "revision/core.py",
    ]
    paths += [str(path.relative_to(root)) for path in sorted((root / "comparator").glob("*.py"))]
    return pin({p: digest((root / p).read_bytes()) for p in paths})


PROGRAM = sources()


def check_file(db):
    need(db.is_file() and not db.is_symlink() and db.stat().st_nlink == 1, "order_file")


def create(db, scope, station, permit):
    answers = dict(scope=scope, station=station, permit=permit)
    need(all(value in VALUES[k] for k, value in answers.items()), "order_values")
    state = dict(
        program=PROGRAM,
        order=secrets.token_hex(16),
        cursor=secrets.token_hex(16),
        answers=answers,
        versions=dict.fromkeys(answers, 1),
        phase="open",
        epoch=1,
        catalog=catalog(),
        receipts={},
        parts={},
        spent=0,
        requests={},
        events=[],
        draft=None,
        inspection=None,
        claim=None,
        total=0,
        interruptions=0,
    )
    need(sources() == PROGRAM, "program_changed")
    with db.open("xb"):
        os.chmod(db, 0o600)
    check_file(db)
    with closing(sqlite3.connect(db)) as cx, cx:
        cx.execute(
            "CREATE TABLE desk (slot INTEGER PRIMARY KEY CHECK(slot=1), payload BLOB NOT NULL, checksum TEXT NOT NULL)"
        )
        cx.execute("INSERT INTO desk VALUES (1,?,?)", (canonical(state), pin(state)))
    return dict(order=state["order"], epoch=1, phase="open")


@contextmanager
def transaction(db, order=None):
    check_file(db)
    with (
        closing(sqlite3.connect(db.resolve().as_uri() + "?mode=rw", uri=True, timeout=15)) as cx,
        cx,
    ):
        cx.execute("BEGIN IMMEDIATE")
        row = cx.execute("SELECT payload,checksum FROM desk WHERE slot=1").fetchone()
        need(row is not None and digest(row[0]) == row[1], "order_damage")
        state = json.loads(row[0])
        need(state["program"] == PROGRAM == sources(), "program_changed")
        need(order is None or order == state["order"], "order_changed")
        yield state
        data = canonical(state)
        if data != row[0]:
            need(sources() == PROGRAM, "program_changed")
            cx.execute("UPDATE desk SET payload=?,checksum=? WHERE slot=1", (data, digest(data)))


def move(state, event, **details):
    state["events"].append(dict(epoch=state["epoch"], event=event, **details))
    state["cursor"] = secrets.token_hex(16)


def amend(db, epoch, key=None, value=None):
    """No silent un-withdraw. An equal-value update also revokes the old decision."""
    with transaction(db) as s:
        need(s["epoch"] == epoch and s["phase"] in OPEN, "stale_or_closed")
        if key is None:
            need(value is None, "withdraw_value")
            s["phase"] = "withdrawn"
            s["receipts"] = {}
            s["parts"] = {}
        else:
            need(key in VALUES and value in VALUES[key], "amend_value")
            s["answers"][key] = value
            s["versions"][key] += 1
            s["receipts"].pop(key, None)
            s["phase"] = "open"
        s.update(epoch=epoch + 1, spent=0, draft=None, inspection=None, claim=None)
        move(s, "amend" if key else "withdraw", key=key)
        return dict(epoch=s["epoch"], phase=s["phase"])
