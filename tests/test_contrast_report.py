"""Exercise the public v44 report projection. No native engine is invoked."""

import base64
import hashlib
import json
import re
from collections import Counter
from pathlib import Path

import pytest

from copperloop.contrast import report

ARCHIVE = Path(__file__).resolve().parents[1] / "docs" / "evaluation" / "v44"


@pytest.fixture
def records():
    def read(name):
        return json.loads((ARCHIVE / f"{name}.json").read_text(encoding="utf-8"))

    return read("summary"), read("assignments")["allocation"], read("gates")


def test_frozen_population_and_stratified_assignments_remain_separate(records):
    summary, allocation, encoded = records
    packed = report._pack(*records)
    assert not packed["preview"] and packed["fixed"]
    assert sum(x["total"] for x in packed["population"].values()) == 4284
    assert sum(x["reachable"] for x in packed["population"].values()) == 89
    assert sum(x["full"]["repair"] for x in packed["population"].values()) == 82
    assert len(packed["arms"]) == 7 and len(packed["cases"]) == 24
    assert len(packed["groups"]) == 12 and all(g["n"] == 2 for g in packed["groups"])
    assert len(packed["cases"]) * len(packed["arms"]) == 168
    assert len(packed["evidence"]) == 64
    assert (
        sum(bool(item["missing"]) for item in packed["evidence"].values())
        == summary["totals"]["missing_metrics"]
    )
    for case in packed["cases"]:
        key = case["key"]
        assert case["moves"] == allocation["selected"][key]
        assert key in allocation["groups"][case["family"] + "/" + case["layer"]]["selected"]
        assert all(x["clean"] == (encoded[x["key"]] == "0" * 27) for x in case["choices"])
        assert {x["key"] for x in case["choices"]} == set(report._options(key))
        assert set(case["moves"].values()) <= {key, *report._options(key)}
        if case["layer"] != "passing":
            assert any(x["clean"] for x in case["choices"]) == case["layer"].startswith("adjacent")
    for key, item in packed["evidence"].items():
        assert "".join(f"{n:03x}" for n in item["masks"]) == encoded[key]


def test_per_draft_evidence_reconstructs_published_totals_and_family_filters(records):
    archive = records[0]["native"]
    packed = report._pack(*records)
    for family in (None, "single", "divider"):
        starts = [c for c in packed["cases"] if family is None or c["family"] == family]
        expected = archive["decisions"] if family is None else archive["by_family"][family]
        for arm in packed["arms"]:
            counts = Counter()
            for sample in starts:
                key = sample["key"]
                outcome = sample["moves"][arm]
                initial = packed["evidence"][key]["status"]
                final = packed["evidence"][outcome]["status"]
                counts["edits"] += key != outcome
                counts["passed"] += final == "pass"
                if "unresolved" in (initial, final):
                    counts["unresolved"] += 1
                elif initial == "pass":
                    counts["preserved" if final == "pass" else "damage"] += 1
                else:
                    counts["repair" if final == "pass" else "still_failing"] += 1
            assert all(counts[k] == n for k, n in expected[arm].items() if k != "tests")


def test_closed_html_escapes_untrusted_fields_and_refuses_overwrite(records, tmp_path):
    summary = records[0]
    attack = "</script><img src=x onerror=alert(1)>"
    row = next(iter(summary["native"]["observations"].values()))
    row.update(issue=attack, hidden="private_board_text", missing=["private_metric", attack])
    out = tmp_path / "review" / "page.html"
    report.render(*records, out)
    page = out.read_text(encoding="utf-8")
    data, script = re.findall(r"<script[^>]*>(.*?)</script>", page, re.S)
    assert json.loads(data) == report._pack(*records)
    assert attack not in page and "private_board_text" not in page and "private_metric" not in page
    assert "首轮模拟调试预览" not in page
    assert "标称最近" in page and "相对变化最小" in page and "跳过短路电流" in page
    integrity = base64.b64encode(hashlib.sha256(script.encode()).digest()).decode("ascii")
    assert "default-src 'none'" in page and "'sha256-" + integrity + "'" in page
    assert not any(
        token in page
        for token in (
            "http://",
            "https://",
            "innerHTML",
            "eval(",
            "fetch(",
            "XMLHttpRequest",
            "document.write(",
        )
    )
    ids = re.findall(r'\bid="([a-zA-Z]+)"', page)
    expected = {
        "population",
        "native",
        "moves",
        "family",
        "stratum",
        "draft",
        "arm",
        "paired",
        "neighbors",
        "prev",
        "next",
        "reset",
        "coverage",
        "conditions",
        "glossary",
    }
    assert expected <= set(ids) and len(ids) == len(set(ids))
    with pytest.raises(FileExistsError):
        report.render(*records, out)
    assert page == out.read_text(encoding="utf-8")


def test_conflicts_missing_metrics_and_debug_banner_survive_projection(records, tmp_path):
    summary, allocation, _ = records
    summary["preview"] = True
    k = next(iter(allocation["selected"]))
    summary["native"]["observations"][k] = dict(status="unresolved", issue="record_disagreement")
    out = tmp_path / "debug.html"
    report.render(*records, out)
    text = out.read_text(encoding="utf-8")
    assert "首轮模拟调试预览" in text
    data = json.loads(
        re.search(r'<script id="data" type="application/json">(.*?)</script>', text, re.S)[1]
    )
    assert data["preview"]
    assert data["evidence"][k]["conflict"] and data["evidence"][k]["status"] == "unresolved"


@pytest.mark.parametrize(
    "fault",
    ["assignment", "count", "mask", "missing", "wrong_edit", "bad_key", "invalid_state", "sample"],
)
def test_invalid_inputs_do_not_emit_a_review(records, fault, tmp_path):
    summary, allocation, encoded = records
    k = next(iter(allocation["selected"]))
    if fault == "assignment":
        del allocation["selected"][k]["forced"]
    if fault == "count":
        summary["totals"]["distinct_filesets"] += 1
    if fault == "mask":
        encoded[k] = "200" * 9
    if fault == "missing":
        del encoded[k]
    if fault == "wrong_edit":
        allocation["selected"][k]["keep"] = allocation["selected"][k]["forced"]
    if fault == "bad_key":
        allocation["selected"][k]["forced"] = "</script>"
    if fault == "invalid_state":
        summary["native"]["observations"][k]["status"] = "unknown"
    if fault == "sample":
        allocation["groups"]["single/passing"]["size"] += 1
    out = tmp_path / "invalid.html"
    with pytest.raises(ValueError):
        report.render(*records, out)
    assert not out.exists()
