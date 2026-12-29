import asyncio
import json
import shutil
from pathlib import Path

import pytest
from pydantic_ai.messages import ModelResponse, TextPart, ToolCallPart, ToolReturnPart
from pydantic_ai.models.function import FunctionModel
from sexpdata import dumps

from copperloop.board import child, children, read_board
from copperloop.cli import main
from copperloop.eco.paired import planner, runner
from copperloop.eco.paired.orders import PAIRS, Proposal
from copperloop.eco.paired.report import audit
from copperloop.eco.paired.verifier import chain, integrity
from copperloop.real.sources import DEFAULT_CACHE, PLACEMENT_SOURCES

DOC = Path(__file__).resolve().parents[1] / "docs/eco/paired"


def archive():
    return json.loads((DOC / "summary.json").read_bytes())


@pytest.mark.parametrize(
    "update",
    [
        dict(a=[True, 1]),
        dict(b=[1, 9]),
        dict(a=[0.5, 0]),
        dict(order=[1, 1, 2, 4]),
        dict(order=[1, 3, 4]),
        dict(extra=0),
    ],
)
def test_input_boundary(update):
    with pytest.raises(ValueError):
        Proposal.model_validate({**runner.example(), **update})


def test_topology():
    a, b, c, d = (0, 0), (1, 1), (2, 0), (1, 2)
    assert chain([(b, a), (b, c)], (a, c))
    assert not chain([(a, b), (b, c), (b, d)], (a, c))
    assert not chain([(a, b), (b, c), (c, a)], (a, c))
    assert not chain([(a, b), (b, c)], (a, d))
    assert not chain([(a, (1, 1)), ((1, 1), (0, 1)), ((0, 1), (1, 0))], (a, (1, 0)))


def test_report_and_design(tmp_path, monkeypatch):
    monkeypatch.setattr(runner, "live_model", lambda *a, **kw: pytest.fail("No live model"))
    data = archive()
    stats = audit(data)
    assert stats == json.loads((DOC / "statistics.json").read_bytes())
    assert len(data["rows"]) == 20
    assert all(t["case"] != "E10" for t in data["rows"] if t["arm"] == "transfer")
    assert all(0 < s["passing_orders"] <= s["routable"] <= 24 for s in stats["boards"].values())
    assert main(["eco", "report", str(DOC / "summary.json"), "--out", str(tmp_path)]) == 0
    html = next(tmp_path.glob("bench-*/index.html")).read_text()
    assert "__DATA__" not in html and "__STUDY_CSS__" not in html
    assert (
        json.loads(
            html.split('id="report-data" type="application/json">')[1].split("</script>")[0]
        )["stats"]
        == stats
    )
    data.update(model=None, rows=[], design=runner.design(list(PAIRS), 0))
    assert audit(data)["targets"]["cold"]["n"] == 0


def test_same_sites_different_priority():
    d = archive()
    for k in ("E10", "E11"):
        sweep = d["controls"][k]["sweep"]
        assert len(sweep) == 24
        assert sweep[0]["grade"]["passed"]
        assert len({tuple(t["proposal"]["a"] + t["proposal"]["b"]) for t in sweep}) == 1
    reverse = d["controls"]["E10"]["sweep"][-1]["grade"]
    assert reverse["checks"]["drc"] and reverse["checks"]["connected"]
    assert not reverse["checks"]["skew"] and reverse["score"] == 0
    assert d["controls"]["E11"]["sweep"][-1]["failure"]["blocking_indices"] == [4]


@pytest.mark.parametrize(
    "change",
    [
        "body",
        "launch",
        "order",
        "position",
        "length",
        "score",
        "copper",
        "answer",
        "reply",
        "schedule",
        "budget",
        "usage",
        "copy",
    ],
)
def test_tamper_rejected(change):
    d = archive()
    t = d["controls"]["E10"]["sweep"][0]
    g = t["grade"]
    if change == "body":
        d["cases"]["E10"]["bodies"][0][0] = "invalid"
    if change == "launch":
        d["cases"]["E10"]["pins"][2]["J1.2"][0] += 1
    if change == "order":
        t["proposal"]["order"].reverse()
    if change == "position":
        g["positions"]["placements"][0]["x"] += 0.25
    if change == "length":
        g["routes"][0]["length_mm"] += 0.1
    if change == "score":
        g["score"] = 1000
    if change == "copper":
        g["routes"][0]["segments"].pop()
    if change == "answer":
        d["design"]["cold"] += json.dumps(runner.example())
    if change == "reply":
        d["rows"][0]["replies"][0]["passed"] = True
    if change == "schedule":
        d["rows"].reverse()
    if change == "budget":
        d["rows"][0]["attempts"] *= 5
    if change == "usage":
        d["rows"][0]["usage"]["output_tokens"] = -1
    if change == "copy":
        d["controls"]["E12"]["copy"]["proposal"]["a"] = [5, 5]
    with pytest.raises(ValueError):
        audit(d)


def test_real_mcp_replans_without_exposing_control(monkeypatch, tmp_path):
    d = archive()
    sweep = d["controls"]["E10"]["sweep"]
    calls = [
        ("inspect_pair", {}),
        ("probe_sites", dict(sites=[dict(a=[1, 1], b=[0, -1])])),
        ("submit_pair", dict(proposal=sweep[-1]["proposal"])),
        ("submit_pair", dict(proposal=sweep[0]["proposal"])),
    ]

    def step(messages, info):
        offered = {t.name for t in info.function_tools}
        responses = [p.content for m in messages for p in m.parts if isinstance(p, ToolReturnPart)]
        if not calls:
            assert not offered and responses[-1]["passed"]
            return ModelResponse(parts=[TextPart("done")])
        name, args = calls.pop(0)
        assert name in offered
        if name == "inspect_pair":
            assert offered == {"inspect_pair"}
        if name == "probe_sites":
            assert "controls" not in responses[-1]
        if name == "submit_pair" and not calls:
            assert responses[-1]["failed"] == ["length", "skew"] and responses[-1]["remaining"] == 3
        return ModelResponse(parts=[ToolCallPart(name, args)])

    monkeypatch.setattr(planner, "read_board", lambda _: None)
    monkeypatch.setattr(planner, "probe", lambda *_: dict(placement_problems=[{}]))
    monkeypatch.setattr(
        planner, "measure", lambda *args: sweep[-1] if args[-1].order[0] == 4 else sweep[0]
    )
    result = asyncio.run(planner.execute(tmp_path, None, d["cases"]["E10"], FunctionModel(step)))
    assert not result["error"] and len(result["attempts"]) == 2
    assert result["replies"][-1]["remaining"] == 0 and len(result["probes"]) == 1


def test_blind_artifact_grading_and_frozen_copper(tmp_path):
    if (
        not shutil.which("kicad-cli")
        or not (DEFAULT_CACHE / "rp2040" / PLACEMENT_SOURCES["rp2040"]["commit"]).exists()
    ):
        pytest.skip("Requires KiCad and the pinned RP2040 source")
    o = PAIRS["E10"]
    before, view = runner.export(tmp_path / "work", o, DEFAULT_CACHE)
    root = read_board(before)
    assert set(view) == {"order", "bodies", "pins", "fixed_length_mm"}
    t = planner.measure(root, before, o, tmp_path / "candidate", Proposal(**runner.example()))
    assert t["grade"]["passed"]
    board = tmp_path / "candidate/submission.kicad_pcb"
    original = board.read_bytes()
    assert (
        main(["eco", "grade", "--case", "E10", "--board", str(board), "--out", str(tmp_path)]) == 0
    )
    assert board.read_bytes() == original
    for kind in ("via", "segment"):
        altered = read_board(board)
        obj = next(
            x
            for x in children(altered, kind)
            if kind == "via" or child(x, "uuid")[1] in o.launches[0].locked
        )
        child(obj, "uuid")[1] = "00000000-0000-4000-8000-000000000015"
        assert not integrity(root, o, altered)
    board.write_text(dumps(altered))
    assert (
        main(["eco", "grade", "--case", "E10", "--board", str(board), "--out", str(tmp_path)]) == 1
    )
    assert (
        main(["eco", "grade", "--case", "E10", "--board", str(before), "--out", str(tmp_path)]) == 1
    )


@pytest.mark.parametrize("success", [False, True])
def test_practice_honors_feedback_and_slot_budget(monkeypatch, tmp_path, capsys, success):
    d = archive()
    view = d["cases"]["E10"]
    failed = [t for t in d["controls"]["E10"]["sweep"] if not planner.won(t)]
    good = d["controls"]["E10"]["sweep"][0]
    trials = [failed[0], good] if success else [*failed[:4], good]
    sites = [{"a": [-1, 2], "b": [0, 1]}]
    prompts = [sites, sites, {}, failed[0]["proposal"], sites, *(t["proposal"] for t in trials)]
    measured = []

    def submit(root, before, order, folder, proposal):
        n = len(measured)
        assert folder.name == f"{n + 1:02}"
        assert proposal.model_dump() == trials[n]["proposal"]
        measured.append(proposal)
        return trials[n]

    monkeypatch.setattr(runner, "export", lambda *_: (None, view))
    monkeypatch.setattr(runner, "read_board", lambda _: None)
    monkeypatch.setattr(runner, "probe", lambda *_: dict(placement_problems=[{}]))
    monkeypatch.setattr(runner, "measure", submit)
    monkeypatch.setattr("sys.stdin", map(json.dumps, prompts))
    assert main(["eco", "practice", "--case", "E10", "--out", str(tmp_path)]) == int(not success)
    out = capsys.readouterr()
    assert out.err.count("Rejected input") == 4
    lines = [json.loads(line) for line in out.out.splitlines() if line.startswith("{")]
    assert lines[:2] == [view, dict(placement_problems=[{}])]
    assert len(measured) == (2 if success else 4)
    assert lines[2:] == [planner.feedback(t, 3 - i) for i, t in enumerate(trials[:4])]
    assert lines[-1]["remaining"] == 0
