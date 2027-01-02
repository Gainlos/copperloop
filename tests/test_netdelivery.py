import shutil
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.netdelivery import runner as r

BASE = Path("docs/evaluation/v107")


@pytest.fixture(scope="module")
def evidence():
    spec, record, logs = r.load(BASE)
    return spec, record, logs, r.prior.load(BASE.parent / "v106")[1]


def test_pairs(evidence):
    spec, meta, logs, past = evidence
    report = r.check(BASE)
    assert report["projects"] == 12 and report["matched"] == 40 and report["calls"] == 1314
    assert report["batches"][0] == report["batches"][1]
    assert report["batches"][0] == {
        "first": {"review": 3, "pass": 3, "escape": 2},
        "free8": {"pass": 8},
        "free12": {"pass": 8},
        "fixed8": {"pass": 5, "review": 3},
        "fixed12": {"pass": 5, "review": 3},
    }
    assert len(spec["clients"]) == 5 and all(
        set(v) == {"participant.py", "guest.py", "tests.py", "__init__.py"}
        for v in spec["clients"].values()
    )
    assert all(len(v["reports"]) == 2 for v in meta["receipts"].values())
    assert r.audit.grade(spec, logs, meta["receipts"], past) == report


@pytest.mark.parametrize(
    "flaw",
    [
        "wrong_module",
        "reply",
        "queries",
        "frames",
        "stock",
        "time",
        "points",
        "margin",
        "receipt",
        "handoff",
        "empty",
        "order",
    ],
)
def test_reject_forgery(evidence, flaw):
    spec, meta, logs, past = evidence
    groups = [dict(g) for g in logs]
    key = "134578-free8"
    rec = groups[0][key] = deepcopy(groups[0][key])
    delivery = rec["delivery"]
    receipts = deepcopy(meta["receipts"])
    if flaw == "wrong_module":
        rec["transport"]["environment"]["modules"].append("grades.py")
    if flaw == "reply":
        rec["ledger"][1]["reply"]["margins"][0] += 1
    if flaw == "queries":
        rec["transport"]["queries"].pop()
    if flaw == "frames":
        rec["transport"]["trace"]["received"][0] += 1
    if flaw == "stock":
        delivery["design"][1] += 1
    if flaw == "time":
        rec["elapsed_ms"] = -1
    if flaw == "points":
        delivery["points"][0] += 1
    if flaw == "margin":
        delivery["margins"][0] += 1
    if flaw == "receipt":
        receipts[r.pin(delivery["files"])]["reports"][1]["parity"] = 1
    if flaw == "handoff":
        delivery["files"]["bom.csv"] = "x"
    if flaw == "empty":
        rec["delivery"] = None
    if flaw == "order":
        rec["reverse"] = True
    with pytest.raises(ValueError):
        r.audit.grade(spec, groups, receipts, past)


@pytest.mark.parametrize("fault", ["timeout", "runtime_error", "project_error"])
def test_runtime_separate(evidence, fault):
    _, _, logs, past = evidence
    index, arm = 134578, "free8"
    bad = deepcopy(logs[0][f"{index}-{arm}"])
    bad["delivery"] = None
    if fault == "project_error":
        bad["error"] = "ValueError"
    else:
        bad["transport"] = {"issue": fault, "trace": {}}
        bad["ledger"] = bad["ledger"][:1]
    assert r.audit.exchange(bad, index, arm, past[str(index)][arm]) == fault


def test_review_cannot_smuggle_saved_project(evidence):
    _, _, logs, past = evidence
    bad = deepcopy(logs[0]["174180-fixed8"])
    bad["delivery"] = logs[0]["134578-free8"]["delivery"]
    with pytest.raises(ValueError, match="review artifact"):
        r.audit.exchange(bad, 174180, "fixed8", past["174180"]["fixed8"])


@pytest.mark.parametrize("name", ("PLAN.md", "study.json", "protocol.json", "sessions.json.gz"))
def test_seal(tmp_path, name):
    for folder in ("v106", "v107"):
        shutil.copytree(BASE.parent / folder, tmp_path / folder)
    (tmp_path / "v107" / name).write_bytes(b"{}")
    with pytest.raises(ValueError):
        r.load(tmp_path / "v107")
