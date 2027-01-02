"""Policy isolation, invalid requests, budget consumption and transcript integrity."""

import asyncio
import json
from hashlib import sha256
from pathlib import Path

import pytest
from sexpdata import Symbol

from copperloop.cli import main
from copperloop.inspection import audit, session, view

ARCHIVE = Path(__file__).parents[1] / "docs/evaluation/v15/controls"


def sample(mode="aliased"):
    root = [Symbol("kicad_pcb")]
    for ref in ["U1"] + [f"R{i}" for i in range(1, 23)]:
        root.append(
            [
                Symbol("footprint"),
                "test",
                [Symbol("property"), "Reference", ref],
                [Symbol("property"), "Value", "1k"],
                [Symbol("pad"), "1", [Symbol("net"), "hidden"]],
                [Symbol("pad"), "1", [Symbol("net"), "hidden"]],
                [Symbol("pad"), "2", [Symbol("net"), "GND"]],
            ]
        )
    brief = dict(case="X", ports=[dict(reference="U1", pin="1", driven_net="VIN")])
    return view.View(root, brief, mode, "test")


def test_aliases_pages_and_resolution():
    board = sample()
    first = board.connections("U1", "1")
    assert first["next"] == 16 and len(first["terminals"]) == 16
    assert len(board.connections("U1", "1", 16)["terminals"]) == 7
    ref = first["terminals"][0]["reference"]
    assert "hidden" not in json.dumps(board.component(ref))
    assert set(board.decode({ref: "1k"})) <= set(sample("named").parts)
    with pytest.raises(ValueError):
        board.decode({"R1": "1k"})
    assert board.component("R1") == {"error": "unknown_reference"}
    assert board.component(ref, -1) == {"error": "invalid_offset"}
    assert board.connections("U1", "55") == {"error": "unknown_pin"}


def test_parallel_calls_serialize_and_stop_after_two_invalid_attempts(tmp_path):
    host = session.Session(sample(), tmp_path / "session", None)

    async def exercise():
        attempts = [{"changes": {"R1": "1k"}}, {"changes": {"x": float("nan")}}, {"changes": {}}]
        replies = await asyncio.gather(*(host.act("submit_changes", a) for a in attempts))
        assert replies[0]["status"] == replies[1]["status"] == "invalid_artifact"
        assert replies[1]["state"] == "budget_exhausted"
        assert replies[2]["error"] == "session_closed"

    asyncio.run(exercise())
    assert host.finish()["submissions"] == 2
    assert b"NaN" not in (host.out / "events.jsonl").read_bytes()
    assert not list(host.out.glob("try-*"))


def test_invalid_or_extra_reads_count(tmp_path):
    host = session.Session(sample(), tmp_path / "session", None)
    for i in range(view.MAX_ACTIONS):
        r = asyncio.run(host.act("component", {"reference": "U1", "file": "/path"}))
        assert r["error"] == "invalid_tool_or_arguments" and r["actions_left"] == 11 - i
    assert host.finish()["status"] == "budget_exhausted"


@pytest.mark.parametrize(
    ("reason", "state"), [("kicad_timeout", "timeout"), ("IOError", "runtime_error")]
)
def test_runtime_failures_are_never_retries(tmp_path, reason, state):
    def broken(path, folder):
        return dict(status="runtime_error", passed=None, reason=reason)

    host = session.Session(sample(), tmp_path / "session", broken)
    reply = asyncio.run(host.act("submit_changes", {"changes": {}}))
    assert reply["state"] == state and reply["passed"] is None
    assert host.finish()["status"] == state


def test_inspection_archive_and_viewer(tmp_path):
    checked = audit.check(ARCHIVE)
    assert checked["native_submissions"] == 36 and checked["accepted"]
    assert checked["models"] == 0
    assert checked["controls"]["replay"]["final"] == 4
    assert checked["controls"]["repair"]["recovered"] == 8
    assert sum(t["actions"] for t in checked["trials"]) == 196
    page = tmp_path / "sessions.html"
    assert main(["inspect", "report", str(ARCHIVE), "--out", str(page)]) == 0
    assert "__SESSION_DATA__" not in page.read_text() and 'src="http' not in page.read_text()


@pytest.mark.parametrize("fault", ("grade", "query", "order", "budget", "timing"))
def test_redigested_tamper_is_rejected(fault):
    rows = [json.loads(line) for line in (ARCHIVE / "sessions.jsonl").read_bytes().splitlines()]
    row = rows[3]
    events = row["events"]
    if fault == "grade":
        row["attempts"][0]["values"][0] = 999
    elif fault == "query":
        events[1]["args"]["reference"] = "U99"
    elif fault == "order":
        events.reverse()
    elif fault == "timing":
        events[-1]["elapsed_s"] = -1
    else:
        events[0]["reply"]["actions_left"] = 500
    row["summary"]["events_sha256"] = sha256(
        b"".join((json.dumps(e) + "\n").encode() for e in events)
    ).hexdigest()
    with pytest.raises(ValueError):
        asyncio.run(audit._replay(row))


def test_missing_and_wrongly_classified_records_stay_in_denominator():
    records = [dict(r, issue="missing") for r in audit.plan()["trials"]]
    records[0]["issue"] = "timeout"
    result = audit.summarize(records)
    assert result["counts"] == {"missing": 31, "timeout": 1} and not result["accepted"]
    records[1]["issue"] = "passed"
    with pytest.raises(ValueError):
        audit.summarize(records)
