from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.blind.workorder import canonical, digest, parse
from copperloop.extension import controls
from copperloop.studio import host, ledger, probe, tools

AR = Path(__file__).resolve().parents[1] / "docs/evaluation/v42"


@pytest.fixture
def starting(monkeypatch, tmp_path):
    pcb = b"synthetic board"
    monkeypatch.setattr(tools, "BOARD_SHA256", digest(pcb))
    path = tmp_path / "task"
    source = controls.drawings()["nominal"]
    receipt = ledger.initialize(path, pcb, (AR / "BRIEF.md").read_bytes(), source)
    return path, receipt["head"]


def use(root, head, action, **kwargs):
    return ledger.step(root, head, dict(tool=action, args=kwargs))


def test_resumption_charges_stale_request_and_invalidates_clean_test(starting):
    root, h = starting
    head, v = use(root, h, "draft")
    assert v["remaining"] == tools.MAX - 1
    v["result"]["design"]["parts"].clear()
    with pytest.raises(ValueError, match="stale_session"):
        use(root, h, "draft")
    head, r = use(root, head, "self_test", revision=0, plan=probe.standard())
    assert r["result"]["status"] == "issues"
    head, r = use(root, head, "edit", revision=0, values={"R101": "47k"})
    assert r["revision"] == 1
    head, r = use(root, head, "self_test", revision=1, plan=probe.standard())
    assert r["result"]["passed"] is True
    head, r = use(root, head, "edit", revision=0, values={"R101": "22k"})
    assert not r["ok"] and r["error"] == "stale_revision" and r["remaining"] == tools.MAX - 5
    session, _, _, _ = ledger.open_session(root, head)
    assert session.latest["passed"] and session.design == controls.lowpass()
    head, r = use(root, head, "edit", revision=1, values={"C101": "150n"})
    head, r = use(root, head, "submit", revision=2)
    assert r["result"]["latest_test"] is None and not r["result"]["approved"]
    second, r = use(root, head, "edit", revision=2, values={"C101": "100n"})
    assert second == head and r["error"] == "already_submitted"
    assert len(ledger.open_session(root, head)[-1]) == 7


def test_no_secret_authority_or_unbounded_budget(starting):
    root, h = starting
    for i in range(tools.MAX):
        h, r = use(root, h, "approve", path="/tmp/example")
        assert r["error"] == "unknown_tool" and r["remaining"] == tools.MAX - i - 1
    current, r = use(root, h, "submit", revision=0)
    assert h == current and r["error"] == "budget_exhausted"
    assert not (root / "calls" / "33.json").exists()


@pytest.mark.parametrize(
    ("tool", "args"),
    [
        ("edit", dict(revision=0, values={})),
        ("edit", dict(revision=0, values={"C101": "100n"})),
        ("edit", dict(revision=0, values={"TP101": "10k"})),
        ("edit", dict(revision=0, values={"R101": "999k"})),
        ("propose", dict(revision=0, design={"parts": []})),
        ("draft", dict(extra=1)),
        ("submit", dict(revision=False)),
        ("anchors", dict(file="etc")),
        ("self_test", dict(plan={})),
    ],
)
def test_invalid_operations_preserve_prior_state(starting, tool, args):
    root, h = starting
    current, r = use(root, h, tool, **args)
    assert not r["ok"] and r["remaining"] == tools.MAX - 1
    session, first, head, _ = ledger.open_session(root, current)
    assert session.state == "editing" and session.design == first and head != h


@pytest.mark.parametrize(
    "tamper", ["input", "event", "truncation", "gap", "symlink", "source", "tool", "link"]
)
def test_host_defends_stale_and_tampered_histories(starting, tamper, tmp_path):
    root, h = starting
    head, _ = use(root, h, "draft")
    head, _ = use(root, head, "submit", revision=0)
    event = root / "calls" / "01.json"
    match = "."
    if tamper == "truncation":
        (root / "calls" / "02.json").unlink()
        match = "stale_session"
    elif tamper == "gap":
        event.unlink()
    elif tamper == "event":
        event.write_bytes(canonical(parse(event.read_bytes()) | dict(response="a" * 64)))
    elif tamper == "tool":
        data = parse(event.read_bytes())
        data["call"]["tool"] = "other"
        event.write_bytes(canonical(data))
    elif tamper == "symlink":
        target = event.rename(tmp_path / "original.json")
        event.symlink_to(target)
    elif tamper == "link":
        (tmp_path / "linked").hardlink_to(event)
    elif tamper == "input":
        (root / "input" / "draft.json").write_bytes(canonical(controls.lowpass()))
    else:
        (root / "input" / "source.pcb").write_bytes(b"incorrect")
    with pytest.raises(ValueError, match=match):
        ledger.open_session(root, head)


def test_block_host_review_on_initial_file_drift(starting, monkeypatch):
    root, h = starting
    head, _ = use(root, h, "submit", revision=0)
    monkeypatch.setattr(host, "inputs", lambda *args: (None, controls.lowpass()))
    with pytest.raises(ValueError, match="stale_draft"):
        host.examine(AR, None, None, root, head, "missing")


def test_self_test_cannot_certify_actual_wiring(monkeypatch):
    proposal = controls.drawings()["open_circuit"]
    assert probe.run(proposal, probe.standard())["passed"] is True
    monkeypatch.setattr(host.package, "verify", lambda *args: {})

    def physical(*args, mode):
        assert mode == "physical"
        return dict(status="physical_failure", physical=dict(checks=dict(native=False)), receipt={})

    monkeypatch.setattr(host.sandbox, "invoke", physical)
    result = host.preflight(None, None, "image", proposal)
    assert result["status"] == "issues" and result["electrical"]["status"] == "clean"
    monkeypatch.setattr(
        host.sandbox, "invoke", lambda *args, **kwargs: dict(status="unresolved", issue="timeout")
    )
    assert host.preflight(None, None, "image", proposal)["status"] == "issues"
    monkeypatch.setattr(
        host.sandbox,
        "invoke",
        lambda *args, **kwargs: dict(status="physical_only", physical={"checks": {}}, receipt={}),
    )
    with pytest.raises(ValueError, match="incomplete_preflight"):
        host.preflight(None, None, "image", proposal)


def test_no_unapproved_or_stale_handoff(starting, tmp_path):
    root, h = starting
    dialog, _, _, _ = ledger.open_session(root, h)
    with pytest.raises(ValueError, match="submission_required"):
        host.deliver_for_test(None, dialog, tmp_path / "not-exported")
    assert not (tmp_path / "not-exported").exists()


def test_envelope_cannot_be_reused_across_sessions(starting, tmp_path):
    first, h = starting
    initial = ledger.open_session(first, h)[1]
    other = tmp_path / "other"
    second = ledger.initialize(
        other, b"synthetic board", (AR / "BRIEF.md").read_bytes(), deepcopy(initial)
    )
    assert h != second["head"]
    with pytest.raises(ValueError, match="stale_session"):
        use(other, h, "submit", revision=0)


def test_no_overwrite_of_seed_or_protected_directories(starting):
    root, h = starting
    with pytest.raises(ValueError, match="output_exists"):
        ledger.initialize(root, b"unused", b"unused")
    with pytest.raises(ValueError, match="protected_destination"):
        ledger.initialize(root / "new", b"unused", b"unused", protected=(root,))
    assert ledger.open_session(root, h)[2] == h
