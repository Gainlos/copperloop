import copy
from pathlib import Path

import pytest

from copperloop.blind.workorder import digest
from copperloop.blindprobe import audit as origin
from copperloop.crossmeter import analysis, archive, receipts, study, view
from copperloop.docking.contract import pin
from copperloop.revision import core

ROOT = Path("docs/evaluation/v90")


@pytest.fixture(scope="module")
def capture():
    return archive.load(ROOT)


def test_counts_and_protocol(capture):
    summary, scores, data = capture
    meta = core._read_record(ROOT / "study.json")
    for name, value in meta["drivers"].items():
        assert value == digest((Path("ci") / name).read_bytes())
    assert pin(archive.spec(ROOT)["client"]) == origin.CLIENT
    assert summary["paired"] == dict(both=209, neither=133, linear=138, walk=32)
    assert summary["engineering"] == dict(versions=27, checks=54)
    assert summary["mcp"] == dict(sessions=96, changed=[], runtime=0, timeout=0, mismatches=[])
    assert len(data["grid"]) == 512 and len(data["native"]) == 27
    for arm, n, m in (
        ("hold", 27, 27),
        ("sample", 62, 62),
        ("walk", 253, 241),
        ("linear", 377, 347),
    ):
        result = summary["strata"][arm]
        assert [v["total"] for v in result["by_count"]] == [27, 174, 251, 60]
        assert result["overall"]["functional"] == n and result["overall"]["minimal"] == m
        assert result["overall"]["unresolved"] == 512 - n
    assert len(scores) == 512
    assert scores["L008"]["linear"]["first"] == 15 and scores["L064"]["walk"]["first"] == 16
    assert scores["L008"]["linear"]["decision"] == scores["L064"]["walk"]["decision"]
    html = view.render(summary, scores, data["grid"])
    assert "__MODEL__" not in html and "L511" in html


@pytest.mark.parametrize("arm", study.instrument.ARMS)
def test_subset_recomputed(capture, arm):
    for key in study.sample():
        active = study.meter(key)
        study.participant.act(active.ask, arm)
        ledger = study.compact(active.ledger)
        assert ledger == capture[2]["grid"][key][arm]
        assert len(analysis.steps(key, ledger)) == 1 + len(ledger["points"])
        assert all(
            not any(label in str(t) for label in ("R1", "R4", "R6", "LM393", "LEVER"))
            for t in active.ledger
        )


@pytest.mark.parametrize(
    "field", ["digest", "goal", "duplicates", "over", "negative", "out", "bool", "drop"]
)
def test_ledger_corruption(capture, field):
    key = "L008"
    row = copy.deepcopy(capture[2]["grid"][key]["linear"])
    if field == "digest":
        row["evidence"] = pin([])
    if field == "goal":
        row["decision"] = 1
    if field == "duplicates":
        row["points"][1] = row["points"][0]
    if field == "over":
        row["points"].append(31)
    if field == "negative":
        row["points"][0] = -1
    if field == "out":
        row["points"][0] = 512
    if field == "bool":
        row["points"][0] = True
    if field == "drop":
        row["points"].pop(0)
    with pytest.raises(ValueError):
        analysis.entry(key, row, study.population()[key])


@pytest.mark.parametrize("field", ["contract", "score", "wiring", "omission", "duplication"])
def test_unsupported_receipts(capture, field):
    data = copy.deepcopy(capture[2]["native"])
    a, b = list(data)[:2]
    if field == "contract":
        data[a]["reports"][0]["refilled"] = False
    if field == "score":
        data[a]["checked"]["selection"]["failures"] = ["bad"]
    if field == "wiring":
        data[a]["checked"]["pinout"] = pin(None)
    if field == "omission":
        del data[b]
    if field == "duplication":
        data[a]["checked"]["files"] = data[b]["checked"]["files"]
    with pytest.raises(ValueError):
        receipts.verify(data)
