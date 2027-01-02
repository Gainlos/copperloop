"""Controlled project transfer, public decision replay and evidence mutation tests."""

import json
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.comparator import archive, controls, dashboard, delivery, orders, review
from copperloop.revision import core

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v62"


@pytest.fixture(scope="module")
def data():
    return core._read_record(ROOT / "measurements.json")


def test_full_evidence_and_browser_table():
    report, _, grid = archive.verified(ROOT)
    t = report["totals"]
    assert t["controls_passed"] and t["calibrated"] and not t["withheld"]
    assert t["native_per_batch"] == [19, 19] and t["load_checks_per_batch"] == [34, 34]
    assert t["boards"] == 1 and t["feasible"] == 7 and t["conflicts"] == 2
    assert [t["arms"][k]["passed"] for k in orders.MODES] == [0, 1, 3, 7]
    assert t["arms"]["nominal"]["predicted_pass_rejected"] == 4
    assert report["rows"]["factory"]["submitted"] == report["rows"]["unchanged"]["submitted"]
    assert report["rows"]["unchanged"]["status"] == "wrong_part"
    assert grid["fixed_solution"]["maximum"] == 4
    assert grid["fixed_solution"]["counts"]["4"] == 1
    table = dashboard.payload(report, grid)
    for k, tags in orders.ORDERS.items():
        for plan in table["orders"][k]["plans"].values():
            if not plan["parts"]:
                assert plan["status"] == "review"
                continue
            index = 0
            for axis, value in zip(table["axes"], plan["parts"], strict=True):
                index = index * len(axis) + axis.index(value)
            assert all(table["flags"][t][index] == 0 for t in tags) == (plan["status"] == "pass")


def test_browser_json_to_engineering_receipt(tmp_path):
    path = tmp_path / "C5.json"
    path.write_text(json.dumps(dict(order="C5", design=[orders.TARGET, 110, 120, 330, 18])))
    root = tmp_path / "first"
    mine = delivery.build("C5", "joint", root, path)
    automatic = delivery.build("C5", "joint", tmp_path / "auto")
    assert mine == automatic
    assert delivery.read(root)[-1] == mine["receipt"]
    with pytest.raises(ValueError, match="wrong_receipt"):
        delivery.verify(root, mine["submitted"], "unused", tmp_path / "out")
    assert not (tmp_path / "out").exists()
    with pytest.raises(ValueError, match="order_binding"):
        delivery.build("C7", "joint", tmp_path / "wrong", path)
    with pytest.raises(ValueError, match="no_candidate"):
        delivery.build("C7", "joint", tmp_path / "none")
    assert not (tmp_path / "none").exists()
    (root / "project" / "bom.csv").write_text("")
    with pytest.raises(ValueError, match="project_drift"):
        delivery.read(root)


@pytest.mark.parametrize(
    "raw",
    [
        '{"order":"C1","design":["TLV7031DBVR",100,100,330,0]}',
        '{"order":"C1","design":["TLV7041DBVR",100,100,330,false]}',
        '{"order":"C1","design":["TLV7041DBVR",100.0,100,330,0]}',
        '{"order":"C1","order":"C1","design":["TLV7041DBVR",100,100,330,0]}',
        '{"order":"C1","design":null}',
        "[]",
        " " * 4097,
    ],
)
def test_bad_input(tmp_path, raw):
    path = tmp_path / "selection"
    path.write_text(raw)
    with pytest.raises(ValueError):
        delivery.custom(path, "C1")


@pytest.mark.parametrize(
    "key",
    [
        "position",
        "count",
        "switch",
        "digest",
        "case",
        "drop",
        "status",
        "trials",
        "pin",
        "model",
        "evidence",
        "threshold",
    ],
)
def test_mutated_evidence(data, key):
    p = data["assignments"]["restore"]["submitted"]
    r = deepcopy(data["grades"][p])
    item = r["responses"]["normal"]
    sim = item["simulation"]
    pcb = r["physical"]
    match key:
        case "position":
            pcb["geometry"]["lead_mm"] = 1.0
        case "count":
            pcb["engine"]["structure"]["linked"] -= 1
        case "switch":
            pcb["drive"] = "output"
        case "digest":
            pcb["engine"]["structure"]["layout_sha256"] = "f" * 64
        case "case":
            item["model"]["witnesses"]["steps"]["prediction"]["steps"] = [1, 0, 0, 0, 1]
        case "drop":
            sim["observations"].pop()
        case "status":
            item["status"] = "functional_failure"
        case "trials":
            item["model"]["count"] = 1024
        case "pin":
            r["submitted"] = "a" * 64
        case "model":
            item["model"]["checks"]["high"] = 1
        case "evidence":
            sim["measurements"][0]["values"]["low_v"] = 0
        case "threshold":
            sim["measurements"][0]["rise_bracket_v"][0] = 0
    with pytest.raises(ValueError):
        review.grade(r["job"], controls.stock(10), r)


def test_shared_load_and_omitted_trial(data):
    record = data["grades"][data["assignments"]["left_only"]["submitted"]]
    assert archive.status(record, ["left"]) == "pass"
    assert archive.status(record, ["left", "eco"]) == "functional_failure"
    missing = dict(data, decisions=dict(data["decisions"]))
    del missing["decisions"]["C7/joint"]
    with pytest.raises(ValueError):
        review.inspect(ROOT, missing)
    altered = deepcopy(data["decisions"]["C5/nominal"])
    altered["submission"]["design"][1] = 110
    with pytest.raises(ValueError):
        review.guest("C5/nominal", altered)


@pytest.mark.parametrize("key", ["removed_trace", "wrong_board_part", "wrong_bom"])
def test_block_downgraded_control(data, key):
    r = deepcopy(data["grades"][data["assignments"][key]["submitted"]])
    assert r["status"] == "physical_failure"
    r["physical"].pop("issue")
    r["physical"]["design"] = [orders.TARGET, 100, 100, 330, 10]
    with pytest.raises(ValueError):
        review.grade(r["job"], controls.assignments()[key][1], r)
