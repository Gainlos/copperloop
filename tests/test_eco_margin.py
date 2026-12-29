import json
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.eco.paired import margin, stress

DOC = Path(__file__).resolve().parents[1] / "docs/eco"


def archive(name="margin"):
    return json.loads((DOC / name / "summary.json").read_bytes())


def test_all_sessions_can_be_audited_without_kicad_or_a_model(tmp_path, monkeypatch):
    def unexpected(*args, **kwargs):
        pytest.fail("Report should only replay decisions")

    for name in ("read_board", "probe", "measure", "replay_case", "session"):
        monkeypatch.setattr(stress, name, unexpected)
    assert main(["eco", "report", str(DOC / "margin/summary.json"), "--out", str(tmp_path)]) == 0
    (root,) = tmp_path.glob("bench-*")
    stats = json.loads((root / "statistics.json").read_bytes())
    assert stats == json.loads((DOC / "margin/statistics.json").read_bytes())
    assert stats["splits"]["original"]["saved_on_shared"] == 2
    assert stats["splits"]["local"]["changed"] == 0
    assert stats["totals"]["both"] == 17 and stats["totals"]["neither"] == 16
    assert all(
        t not in (root / "index.html").read_text()
        for t in ("__DATA__", "__PAIR_PLOT__", "__STUDY_CSS__")
    )


def test_direct_simulation_reproduces_original_mcp_control():
    old = archive("recovery")
    for k, c in archive()["cases"].items():
        controls = [r for r in old["cases"][k]["rows"] if r["arm"] == "rescue"]
        for r, ref in zip(c["rows"][:6:2], controls, strict=True):
            assert r["probes"] == ref["probes"]
            assert r["attempts"] == ref["attempts"]
            for reply, original in zip(r["replies"], ref["replies"], strict=True):
                assert reply == {k: v for k, v in original.items() if k != "advice"}


def test_distinct_local_offsets_and_fixed_anchors():
    case = archive()["cases"]["E10"]
    plans = list(margin.locations(case["view"]))
    assert len(plans) == 8
    for i, p in enumerate(plans):
        assert p == case["rows"][6 + 2 * i]["probes"][0]["search"]
        assert len({tuple(c[p["part"]]) for c in p["choices"]}) == 6


def test_edges_require_same_pair_and_unit_axis_step():
    view = archive()["cases"]["E12"]["view"]

    def check(ref, step):
        return margin.edges(
            view,
            dict(
                sites=[dict(b=[0, 0]), dict(b=step)],
                reply=dict(
                    placement_problems=[dict(overlaps=[["R4", "D2"]]), dict(overlaps=[[ref, "R4"]])]
                ),
            ),
        )

    assert check("D2", [0, 1]) == {(1, (0, -1)), (1, (0, 2))}
    assert check("D2", [1, 0]) == {(1, (-1, 0)), (1, (2, 0))}
    assert all(
        not check(ref, step)
        for ref, step in [
            ("D1", [0, 1]),
            ("R5", [0, 1]),
            ("D2", [1, 1]),
            ("D2", [2, 0]),
            ("D2", [0, 0]),
        ]
    )


@pytest.mark.parametrize(
    "change", ["response", "policy", "site", "extra", "order", "cut", "feedback"]
)
def test_rejects_mutated_evidence(change):
    c = archive()["cases"]["E12"]
    row = c["rows"][0]
    plan = deepcopy(row["probes"][0]["search"])
    if change == "response":
        row["probes"][0]["reply"]["placement_problems"][0] = {}
    if change == "policy":
        row["arm"] = "margin"
    if change == "site":
        row["probes"][0]["sites"][0]["b"][0] += 1
    if change == "extra":
        row["probes"] *= 2
    if change == "order":
        row["attempts"][0]["proposal"]["order"].reverse()
    if change == "cut":
        row["attempts"].pop()
        row["replies"].pop()
    if change == "feedback":
        row["replies"][0]["remaining"] = 0
    with pytest.raises(ValueError):
        stress.validate(row, c["view"], plan, "exact")
