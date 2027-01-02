from collections import Counter
from pathlib import Path

import pytest

from copperloop.suite import ledger
from copperloop.suite.audit import read
from copperloop.suite.pack import digest

DATA = Path(__file__).resolve().parents[1] / "docs/evaluation"
ARCHIVE = DATA / "v27/ledger"


@pytest.fixture(scope="module")
def cards():
    return read(ARCHIVE / "cards.json")


def test_six_sources_recompute():
    result = ledger.check(DATA, ARCHIVE)
    assert result["trials"] == 101 and result["passed"] == 22 and result["tasks"] == 11
    assert len(result["drc"]["incomplete"]) == 16 and result["drc"]["met"] == 27
    assert result["drc"]["excluded"] == ["D01/unknown"]
    assert result["frontend"]["excluded"] == ["W01/joint-unsupported"]


def test_every_requirement_is_traceable(cards):
    sources = {key: read(DATA / meta["path"]) for key, meta in cards["sources"].items()}
    seen = Counter()
    for row in cards["records"]:
        source = sources[row["archive"]]
        assert ledger.pointer(source, row["pointer"][1:])["passed"] is row["passed"]
        lines = cards["briefs"][row["task"]]["text"].splitlines()
        checked = {}
        for item in row["checks"]:
            assert lines[item["line"] - 1].strip() and item["files"]
            assert item["source"].startswith(row["pointer"] + "/")
            ledger.pointer(source, item["source"][1:])
            blocks = item["blocked_by"]
            assert (item["state"] == "blocked") == bool(blocks)
            assert all(checked[p] in ("failed", "blocked") for p in blocks)
            checked[item["id"]] = item["state"]
            seen[item["state"]] += 1
        assert row["passed"] is (set(checked.values()) == {"met"})
    assert seen == dict(met=998, failed=118, blocked=160)
    assert digest(cards) == read(ARCHIVE / "summary.json")["cards_sha256"]


def test_equal_scores_can_have_distinct_causes(cards):
    items = {r["id"]: r for r in cards["records"]}
    a, b = items["K01/perpendicular"], items["K01/height"]
    assert a["score"] == b["score"] == 0.10
    assert [c["id"] for c in a["checks"] if c["state"] == "failed"] == ["L02/contacts"]
    assert [c["id"] for c in b["checks"] if c["state"] == "failed"] == ["L01/height"]
    assert all(c["state"] != "blocked" for c in b["checks"])
    blocked = [c for c in a["checks"] if c["state"] == "blocked"]
    assert len(blocked) == 6 and all(c["blocked_by"] == ["L02/contacts"] for c in blocked)


def test_cannot_drop_failures_or_count_unmeasured_outcomes():
    fail = dict(severity="major", state="failed")
    assert ledger.score([fail] * 2)["score"] == 0.57
    assert ledger.score([fail] * 99)["score"] == 0.4
    with pytest.raises(ValueError):
        ledger.score([{"state": "blocked"}])
    c = ledger.Card({"status": "missing"}, ["patch.json"])
    c.add("added", "status", passed=False)
    with pytest.raises(ValueError, match="blocked"):
        c.add("delivery", "status", depends=["added"], passed=True)
    with pytest.raises(ValueError, match="Repeated"):
        c.add("added", "status", passed=True)
    with pytest.raises(ValueError, match="Missing"):
        c.add("timing", "status")
