"""Offline reproducibility of masks, firmware, copper evidence and native records."""

import shutil
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.chord import (
    archive,
    assembly,
    audit,
    dashboard,
    decoder,
    firmware,
    matrix,
    physical,
    study,
)
from copperloop.engineering.review import fingerprint

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v69"


@pytest.fixture(scope="module")
def evidence():
    return archive.load(ROOT)


def test_readback_balances(evidence):
    summary, data, items = evidence
    t = summary["totals"]
    assert t["distinct_products"] == 1 and t["normal_designs"] == 11
    assert t["fixed_space"] == 59149440 and t["fixed_ceiling"] == 11
    assert t["native_jobs"] == 14 and t["tested_panels"] == 12 and t["models"] == 0
    assert [t["arms"][a]["passed"] for a in study.ARMS] == [0, 11, 16, 16]
    assert t["arms"]["single"]["min_margin_v"] > 0.5
    assert 0 < t["max_step_delta_v"] < 0.0005
    assert {v["status"] for v in summary["negative"].values()} == {"collision", "decoder_failure"}
    assert len(summary["outcomes"]) == 64
    ui = dashboard.render(summary, data, items)
    assert "__DATA__" not in ui and "http" not in ui and "第三键" in ui
    assert data["records"][summary["outcomes"]["01-bare"]["board"]]["status"] == "measured"


@pytest.mark.parametrize("pair", matrix.pairs())
@pytest.mark.parametrize("arm", study.ARMS)
def test_project_per_order(evidence, pair, arm):
    summary, _, items = evidence
    key = f"{pair[0]}{pair[1]}-{arm}"
    row = summary["outcomes"][key]
    if row["status"] != "pass":
        assert row["collisions"]
        with pytest.raises(ValueError, match="failed_order"):
            archive.submission(summary, items, key)
    else:
        files = archive.submission(summary, items, key)
        assert set(assembly.PATHS.values()) | {decoder.FILE, "bom.csv"} <= set(files)
        assert fingerprint(files) == row["submission"]
        assert len(decoder.read(files[decoder.FILE])) == 512


@pytest.mark.parametrize("value", [True, -1, 512, 0.0, "x", None, 2**32])
def test_decoder_is_data_only(value):
    with pytest.raises(ValueError):
        decoder.emit([value] + [decoder.INVALID] * 511)
    with pytest.raises(ValueError):
        decoder.read(decoder.emit([0] * 512) + b"/* more */")


@pytest.mark.skipif(not shutil.which("cc"), reason="C99 compiler unavailable")
def test_portable_decoder(evidence):
    tables = [x["table"] for x in evidence[2][1].values()]
    assert firmware.verify(tables) == dict(
        headers=64, checked=32832, target="local-host", mcu=False
    )


@pytest.mark.parametrize(
    "tag", ["scan", "step", "missing", "copper", "works", "slots", "drill", "pad", "track", "trace"]
)
def test_evidence_tamper(evidence, tag):
    summary, data, items = evidence
    board = summary["outcomes"]["01-single"]["board"]
    row = deepcopy(data["records"][board])
    p = row["physical"]
    runs = row["measurements"][0]["runs"]
    if tag == "scan":
        runs[0]["patterns"][0]["bits"] = "0" * 9
    if tag == "step":
        runs[0]["patterns"][0]["coarse_v"][0] = 0.123
    if tag == "missing":
        row["measurements"].pop()
    if tag == "copper":
        p["geometry"]["groups"].pop()
    if tag == "works":
        p["engine"]["structure"]["unmatched"] = 1
    if tag == "slots":
        p["slots"][:2] = [1, 0]
    if tag == "drill":
        p["geometry"]["via_count"] += 1
    if tag == "pad":
        p["observation"]["pads"][0][2] += 1
    if tag == "track":
        p["observation"]["tracks"].pop()
    if tag == "trace":
        p["wires"]["tracks"].pop()
    with pytest.raises(ValueError):
        audit.panel(board, items[0][board], row)


def test_physical_reverse_read_without_net_names(evidence):
    _, data, items = evidence
    board = items[2]["reversed"]["board"]
    observed = data["records"][board]["physical"]
    slots, dirs = physical.separate(observed["geometry"])
    assert slots == list(range(9)) and dirs == [-1] + [0] * 8
