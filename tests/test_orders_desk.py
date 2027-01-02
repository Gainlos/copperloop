"""Fault injection on fresh local SQLite files. Native records have separate real drills."""

import itertools
import sqlite3
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from copperloop.dispatch import contract as c
from copperloop.engineering.review import fingerprint
from copperloop.orders import accept, client, service
from copperloop.orders import delivery as d
from copperloop.orders import ledger as l
from copperloop.revision import core

IMAGE = "sha256:" + "a" * 64


@pytest.fixture(scope="module")
def inventory():
    return l.catalog()


@pytest.fixture
def desk(tmp_path, monkeypatch, inventory):
    db = tmp_path / "test.db"
    monkeypatch.setattr(l, "catalog", lambda: inventory)
    monkeypatch.setattr(accept, "grade", grade)
    l.create(db, "single", "left", "allow")
    return db


def grade(variants, data, image):
    return dict(
        eligible=True, image=image, stations={}, records={}, package_sha256=fingerprint(data)
    )


def propose(db):
    call = service.bind(db)
    for _ in range(10):
        state = call("resume", {})
        name, extra = client._next(state)
        result = call(name, dict(request=state["cursor"], cursor=state["cursor"], **extra))
        assert result["status"] == "ok"
        if name == "submit":
            return result
    raise AssertionError


def ready(db):
    assert propose(db)["phase"] == "draft"
    return d.inspect(db, d.status(db)["epoch"], IMAGE)["approval"]


@pytest.mark.parametrize(
    ("scope", "station", "permit"), list(itertools.product(*l.VALUES.values()))
)
def test_all_conditions(desk, scope, station, permit):
    for n, (k, v) in enumerate(zip(l.VALUES, (scope, station, permit), strict=True), 1):
        l.amend(desk, n, k, v)
    before = service.bind(desk)
    state = before("resume", {})
    assert not state["receipts"] and not state["parts"] and state["spent"] == 0
    assert set(state) == {"receipts", "parts", "cursor", "phase", "epoch", "versions", "spent"}
    result = propose(desk)
    world = c.world(scope, station, permit)
    assert set(result["receipts"]) == set(world["required"])
    assert result["spent"] == (6 if world["decision"] == "split" else 4)
    assert result["phase"] == ("review" if world["decision"] == "review" else "draft")
    assert d.status(desk)["interruptions"] == int(scope == "both")
    assert before("permit", dict(request="denied", cursor=result["cursor"])) == {"status": "closed"}


def test_race_retry_changed_authority_and_new_budget(desk):
    l.amend(desk, 1, "scope", "both")
    call = service.bind(desk)
    old = call("resume", {})

    def attempt(i):
        req = dict(request=str(i), cursor=old["cursor"])
        return req, call("permit", req)

    with ThreadPoolExecutor(6) as pool:
        results = list(pool.map(attempt, range(12)))
    [(req, win)] = [(a, b) for a, b in results if b["status"] == "ok"]
    assert sum(r["status"] == "conflict" for _, r in results) == 11
    assert service.bind(desk)("permit", req) == win
    assert call("scope", req) == dict(status="collision")
    assert d.status(desk)["interruptions"] == 1
    l.amend(desk, 2, "permit", "deny")
    assert call("permit", req) == dict(status="recorded")
    fresh = call("resume", {})
    assert not fresh["receipts"] and fresh["spent"] == 0
    assert propose(desk)["phase"] == "review"
    assert d.status(desk)["interruptions"] == 2


@pytest.mark.parametrize("action", ["left", "eco", "split", "review"])
def test_no_unsupported_guess(desk, action):
    call = service.bind(desk)
    state = call("resume", {})
    for i in range(l.LIMIT):
        state = call("submit", dict(request=f"m{i}", cursor=state["cursor"], action=action))
        assert state["status"] == "unsupported" and state["spent"] == i + 1
        assert not state["receipts"]
    assert call("scope", dict(request="more", cursor=state["cursor"])) == dict(
        status="budget_exhausted"
    )
    assert d.status(desk)["draft"] is None


def test_two_stations_requires_proof(desk):
    l.amend(desk, 1, "scope", "both")
    call = service.bind(desk)
    state = call("resume", {})
    for name, extra in (
        ("scope", {}),
        ("permit", {}),
        ("select_parts", dict(target="left")),
        ("select_parts", dict(target="eco")),
    ):
        state = call(name, dict(cursor=state["cursor"], request=state["cursor"], **extra))
    result = call("submit", dict(cursor=state["cursor"], request="s", action="split"))
    assert result["status"] == "unsupported"
    assert propose(desk)["phase"] == "draft"


@pytest.mark.parametrize("phase", ["inspection", "recheck", "copy"])
@pytest.mark.parametrize(
    "change", [(), ("station", "eco"), ("station", "left"), ("permit", "deny")]
)
def test_race_change_revokes_every_pending_step(monkeypatch, desk, phase, change):
    dest = desk.parent / "copy"
    write = core._write_snapshot

    def changed(*a):
        result = (write if phase == "copy" else grade)(*a)
        l.amend(desk, 1, *change)
        return result

    if phase == "inspection":
        propose(desk)
        monkeypatch.setattr(accept, "grade", changed)
        with pytest.raises(ValueError, match="changed_during_inspection"):
            d.inspect(desk, 1, IMAGE)
    else:
        pin = ready(desk)
        if phase == "recheck":
            monkeypatch.setattr(accept, "grade", changed)
        else:
            monkeypatch.setattr(core, "_write_snapshot", changed)
        with pytest.raises(ValueError, match="inspection_required"):
            d.approve(desk, pin, dest)
        with pytest.raises(ValueError, match="no_export"):
            d.verify(desk, pin, dest)
    assert dest.exists() == (phase == "copy")
    assert d.status(desk)["phase"] == ("open" if change else "withdrawn")
    with pytest.raises(ValueError, match="stale_or_closed"):
        l.amend(desk, 1, "scope", "both")


def test_two_approvers_only_one_copy(monkeypatch, desk):
    pin = ready(desk)
    barrier = threading.Barrier(2, timeout=15)

    def both(*args):
        barrier.wait()
        return grade(*args)

    monkeypatch.setattr(accept, "grade", both)

    def invoke(index):
        folder = desk.parent / str(index)
        try:
            d.approve(desk, pin, folder)
        except ValueError as exc:
            assert str(exc) == "inspection_required" and not folder.exists()
            return False
        return d.verify(desk, pin, folder)["verified"]

    with ThreadPoolExecutor(2) as pool:
        assert sum(pool.map(invoke, (1, 2))) == 1
    assert [x["event"] for x in d.status(desk)["events"]].count("claim") == 1


def test_incomplete_write_cannot_retry(monkeypatch, desk):
    pin = ready(desk)

    def abort(*args):
        raise OSError

    monkeypatch.setattr(core, "_write_snapshot", abort)
    with pytest.raises(OSError):
        d.approve(desk, pin, desk.parent / "copy")
    assert d.status(desk)["phase"] == "claimed"
    with pytest.raises(ValueError, match="inspection_required"):
        d.approve(desk, pin, desk.parent / "second")
    assert l.amend(desk, 1)["phase"] == "withdrawn"


@pytest.mark.parametrize("advance", [-1, 900, 1000])
def test_expiry(desk, monkeypatch, advance):
    monkeypatch.setattr(core, "_now", lambda: 10000)
    pin = ready(desk)
    monkeypatch.setattr(core, "_now", lambda: 10000 + advance)
    with pytest.raises(ValueError, match="approval_expired"):
        d.approve(desk, pin, desk.parent / "out")
    assert d.inspect(desk, 1, IMAGE)["approval"] != pin


def test_independent_measurement_required(desk, monkeypatch):
    pin = ready(desk)

    def bad(*a):
        return dict(grade(*a), eligible=False)

    monkeypatch.setattr(accept, "grade", bad)
    with pytest.raises(ValueError, match="recheck_failed"):
        d.approve(desk, pin, desk.parent / "out")
    assert d.inspect(desk, 1, IMAGE)["approval"] is None
    assert d.status(desk)["phase"] == "blocked"


def test_program_change_and_storage_damage(desk, monkeypatch):
    call = service.bind(desk)
    with monkeypatch.context() as m:
        m.setattr(l, "sources", lambda: "changed")
        with pytest.raises(ValueError, match="program_changed"):
            call("resume", {})
    with sqlite3.connect(desk) as db:
        db.execute("UPDATE desk SET checksum='bad'")
    with pytest.raises(ValueError, match="order_damage"):
        d.status(desk)


def test_swapped_database_cannot_use_pipe(desk):
    first = service.bind(desk)
    desk.rename(desk.with_suffix(".save"))
    l.create(desk, "single", "left", "allow")
    with pytest.raises(ValueError, match="order_changed"):
        first("resume", {})


def test_request_rolled_back_before_commit(desk, monkeypatch):
    call = service.bind(desk)
    before = call("resume", {})
    first = l.move

    def fail(*a, **kw):
        first(*a, **kw)
        raise RuntimeError

    op = dict(cursor=before["cursor"], request="retry")
    with monkeypatch.context() as m:
        m.setattr(l, "move", fail)
        with pytest.raises(RuntimeError):
            call("scope", op)
    assert call("resume", {}) == before
    assert call("scope", op)["spent"] == 1
