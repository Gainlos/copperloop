"""Independent physical evidence, cross-order rejection and live MCP hand-off."""

import asyncio
import json
import sys
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from copperloop.chord import decoder
from copperloop.chord.study import pin
from copperloop.ensemble import orders
from copperloop.panel import archive, intake, runner, session
from copperloop.panel import interface as api
from copperloop.revision import core

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v71"


@pytest.fixture(scope="module")
def log():
    return archive.load(ROOT)


@pytest.fixture(scope="module")
def handoff(log):
    entry = log[1]["sessions"]["M2-counterexample"]
    service, result = archive.replay("M2", "counterexample", entry)
    assert result["action"] == "deliver"
    return service.submitted()


def test_matrix(log):
    summary, data = log
    totals = summary["totals"]
    assert totals["sessions"] == 24 and totals["unique_panels"] == 6
    assert totals["paired"] == {"n": 6, "gained": 2, "lost": 0}
    assert [totals["arms"][a]["regular"]["passed"] for a in session.ARMS] == [2, 4, 6]
    assert [totals["arms"][a]["regular"]["probes"] for a in session.ARMS] == [55, 46, 6]
    assert all(a["impossible"]["statuses"] == {"defer": 2} for a in totals["arms"].values())
    for row in data["sessions"].values():
        assert row["trial"]["trace"]["closed"] and not row["trial"]["environment"]["package"]


def test_typed_render_and_independent_consumer(handoff):
    groups = orders.pairs("M2")
    design = intake.read(handoff)
    assert api.make(groups, design) == handoff
    custom = dict(design, wires={"tracks": [], "vias": []})
    exported = api.make(groups, custom)
    result = api.describe(groups, exported)
    assert result["logical"]["ok"] and result["cost"]["length"] == 0 and not result["native"]
    assert intake.read(exported) == custom


def test_same_hardware_invalid_firmware(log, handoff):
    record = log[1]["measurements"][log[0]["decisions"]["counterexample"]["M2"]["board"]]
    project = handoff.copy()
    table = decoder.read(project[decoder.FILE])
    table[511] = 1
    project[decoder.FILE] = decoder.emit(table)
    good, bad = [api.score(orders.pairs("M2"), copy, record) for copy in (handoff, project)]
    assert good["board"] == bad["board"] and good["submission"] != bad["submission"]
    assert good["status"] == "pass" and bad["status"] == "decoder_failure"
    assert bad["signal"]["errors"]["wrong_key"] == 2


def test_frozen_receipt_binding(log, handoff, tmp_path):
    folder = tmp_path / "project"
    core._write_snapshot(folder, handoff)
    record = log[1]["measurements"][log[0]["decisions"]["counterexample"]["M2"]["board"]]
    groups = orders.pairs("M2")
    receipt = dict(
        groups=groups,
        record=record,
        result=api.score(groups, handoff, record),
        image=runner.preset(),
    )
    file = tmp_path / "evidence.json"
    core._write_record(file, receipt)
    args = SimpleNamespace(
        action="verify", key="M2", project=folder, receipt=file, sha256=pin(receipt)
    )
    assert runner.run(args)["result"]["status"] == "pass"
    args.key = "M1"
    with pytest.raises(ValueError, match="receipt_binding"):
        runner.run(args)
    args.key = "M2"
    args.sha256 = "0" * 64
    with pytest.raises(ValueError, match="receipt_binding"):
        runner.run(args)


@pytest.mark.parametrize(
    "change",
    [
        "zero",
        "header",
        "end",
        "packets",
        "args",
        "answer",
        "environment",
        "closure",
        "unknown",
        "budget",
    ],
)
def test_preserve_notification_and_wire_shape(log, change):
    entry = deepcopy(log[1]["sessions"]["M2-counterexample"])
    trial = entry["trial"]
    if change == "zero":
        trial["packets"][1] = 434
    if change == "header":
        trial["trace"]["received"][0] += 1
    if change == "end":
        trial["trace"]["received"][-1] += 1
    if change == "packets":
        trial["trace"]["sent"].pop()
    if change == "args":
        trial["queries"][1]["args"]["diodes"][1] = (
            0 if trial["queries"][1]["args"]["diodes"][1] != 0 else 1
        )
    if change == "answer":
        trial["submission"]["skipped"] += 1
    if change == "environment":
        trial["environment"]["package"] = True
    if change == "closure":
        trial["trace"]["closed"] = False
    if change == "unknown":
        trial["metadata"] = {}
    if change == "budget":
        entry["feedback"].pop()
    with pytest.raises(ValueError):
        archive.replay("M2", "counterexample", entry)


@pytest.mark.parametrize(
    "raw",
    [
        b"{",
        b"[]",
        b"{} ",
        b'{"slots":[],"slots":[]}',
        b"x" * (api.MAX_FILE + 1),
        b"[" * 2048 + b"]" * 2048,
    ],
)
def test_bounded_declarations(raw):
    with pytest.raises(ValueError):
        api.request(raw)


@pytest.mark.parametrize("item", ["extra", "link", "hardlink", "large", "fifo"])
def test_reject_bad_files_before_engine(item, handoff, tmp_path):
    root = tmp_path / "board"
    core._write_snapshot(root, handoff)
    base = root / "bom.csv"
    if item == "extra":
        (root / "extras").mkdir()
    if item == "link":
        base.unlink()
        base.symlink_to(root / decoder.FILE)
    if item == "hardlink":
        (tmp_path / "linked").hardlink_to(base)
    if item == "large":
        base.write_bytes(b"x" * (api.MAX_FILE + 1))
    if item == "fifo":
        import os

        if not hasattr(os, "mkfifo"):
            return
        base.unlink()
        os.mkfifo(base)
    with pytest.raises(ValueError):
        api.directory(root)


def test_budgets_and_submit_once():
    w = session.Workshop(orders.pairs("M5"))
    args = dict(slots=list(range(9)), diodes=[0] * 9)
    with pytest.raises(ValueError):
        w.ask("probe", args)
    assert w.ask("brief", {})["actions"] == 77
    for _ in range(api.PROBES):
        assert not w.ask("probe", args)["ok"]
    with pytest.raises(ValueError, match="probe_budget"):
        w.ask("probe", args)
    with pytest.raises(ValueError, match="unknown_ticket"):
        w.ask("submit", dict(ticket="f" * 64))
    for _ in range(api.ROUTES):
        result = w.ask("route", args)
    with pytest.raises(ValueError, match="route_budget"):
        w.ask("route", args)
    w.ask("submit", dict(ticket=result["ticket"]))
    with pytest.raises(ValueError):
        w.ask("submit", dict(ticket=result["ticket"]))


def test_stdio_delivers_only_after_submit(tmp_path, handoff):
    dest = tmp_path / "approved-name"
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "copperloop", "panel", "serve", "M2", "--out", str(dest)],
    )

    async def live():
        async with stdio_client(params) as pipes, ClientSession(*pipes) as peer:
            await peer.initialize()
            assert {x.name for x in (await peer.list_tools()).tools} == set(session.SCHEMAS)
            brief = await peer.call_tool("brief", {})
            assert brief.structuredContent["actions"] == 66
            assert str(dest) not in json.dumps(brief.structuredContent)
            design = intake.read(handoff)
            design.pop("wires")
            wrong = await peer.call_tool("route", dict(design, out="unexpected"))
            assert wrong.isError and not dest.exists()
            selected = (await peer.call_tool("route", design)).structuredContent
            assert not selected["generated_decoder"] and not dest.exists()
            submit = dict(ticket=selected["ticket"])
            assert (await peer.call_tool("submit", submit)).structuredContent["submitted"]
            assert (await peer.call_tool("submit", submit)).isError

    asyncio.run(asyncio.wait_for(live(), timeout=60))
    assert api.directory(dest) == handoff


def test_report(log):
    from copperloop.panel.dashboard import render

    page = render(log[0])
    assert page.count("<article>") == 24 and page.count("<section ") == 8
    assert page.count('class="probe"') == 55 + 46 + 6 + 12 * 2
    assert "001001111" in page and "K0 + K1 + K8" in page
    assert "交付通过" in page and "用尽预算 · 转人工" in page
