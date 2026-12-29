import json
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.eco.paired import study, transfer

DOC = Path(__file__).resolve().parents[1] / "docs/eco"


def archive():
    return json.loads((DOC / "transfer/summary.json").read_bytes())


def test_frozen_inputs_and_dashboard(tmp_path, monkeypatch):
    data = archive()
    old = json.loads((DOC / "paired/summary.json").read_bytes())
    previous = json.loads((DOC / "search/summary.json").read_bytes())
    assert data["design"]["instructions"] == previous["design"]["instructions"]["adaptive"]
    assert data["design"]["limits"] == previous["design"]["limits"]
    assert data["design"]["policy_files"] == transfer.fingerprint()

    def offline(*a, **kw):
        pytest.fail("Report must require neither model nor board evaluation")

    monkeypatch.setattr(transfer, "live_model", offline)
    monkeypatch.setattr(transfer, "export", offline)
    monkeypatch.setattr(study, "session", offline)
    assert main(["eco", "report", str(DOC / "transfer/summary.json"), "--out", str(tmp_path)]) == 0
    (root,) = tmp_path.glob("bench-*")
    stats = json.loads((root / "statistics.json").read_bytes())
    assert stats == json.loads((DOC / "transfer/statistics.json").read_bytes())
    assert stats["totals"]["adaptive"]["n"] == 8
    assert (
        sum(stats["paired"][key] for key in ["both", "lost", "rescued", "neither", "unpaired"]) == 8
    )
    for key, c in data["cases"].items():
        assert c["view"] == old["cases"][key]
        assert all(
            len(r["attempts"]) <= 4 and len(r["probes"]) <= 1 for r in c["rows"] + c["handoff"]
        )
        contents = (root / key / "index.html").read_text()
        assert "__PAIR_PLOT__" not in contents
        payload = json.loads(
            contents.split('id="report-data" type="application/json">')[1].split("</script>")[0]
        )
        assert payload["view"] == c["view"] and payload["stats"] == stats["boards"][key]["arms"]
        assert payload["handoff"] == c["handoff"]
    assert "__DATA__" not in (root / "index.html").read_text()


def test_no_clear_site_counts_as_a_failed_session():
    case = archive()["cases"]["E12"]
    result = transfer.board_stats(case)["solver"]
    assert result["passed"] == 1 and result["n"] == 3 and result["errors"] == 2
    row = case["rows"][0]
    assert row["error"] == "NoSubmission" and row["attempts"] == []
    assert all(row["probes"][0]["reply"]["placement_problems"])
    slot = next(transfer.slots(0))
    study.validate_session(row, case["view"], slot, {})
    row["probes"][0]["reply"]["placement_problems"][0] = {}
    with pytest.raises(ValueError):
        study.validate_session(row, case["view"], slot, {})


@pytest.mark.parametrize(
    "alter",
    ["goal", "fingerprint", "missing", "swap", "duplicate", "board", "start", "advice", "schedule"],
)
def test_protocol_rejects_changes(alter):
    data = archive()
    a, b = data["cases"].values()
    if alter == "goal":
        a["handoff"][0]["probes"][0]["search"]["goal"] = "neutral"
    if alter == "fingerprint":
        data["design"]["policy_files"]["search"] = "changed"
    if alter == "missing":
        a["handoff"].pop()
    if alter == "swap":
        a["handoff"] = b["handoff"]
    if alter == "duplicate":
        data["design"]["cases"].append("E11")
    if alter == "board":
        a["view"] = b["view"]
    if alter == "start":
        a["handoff"][0]["attempts"][0]["proposal"]["a"][0] += 1
    if alter == "advice":
        a["handoff"][1]["replies"][0]["advice"]["proposal"]["order"].reverse()
    if alter == "schedule":
        a["rows"].reverse()
    with pytest.raises(ValueError):
        transfer.audit(data)


def test_compare_counts_swings_and_missing_replays():
    c = archive()["cases"]["E11"]
    original = [r for r in c["rows"] if r["arm"] == "adaptive"]
    failed = {"grade": None, "proposal": deepcopy(original[0]["attempts"][0]["proposal"])}
    c["handoff"][0]["attempts"] = [failed]
    original[1]["attempts"] = [failed]
    original[2]["attempts"] = [failed]
    c["handoff"][2]["attempts"] = [failed]
    c["handoff"].pop()
    stats = transfer.compare(c)
    assert (
        stats["both"],
        stats["lost"],
        stats["rescued"],
        stats["neither"],
        stats["unpaired"],
    ) == (0, 1, 1, 1, 1)


def test_single_case_without_live_calls():
    d = archive()
    c = d["cases"]["E12"]
    c.update(rows=c["rows"][:3], handoff=[])
    d.update(model=None, cases={"E12": c}, design=transfer.design(["E12"], 0))
    stats = transfer.audit(d)
    assert stats["totals"]["solver"]["n"] == 3 and stats["totals"]["adaptive"]["n"] == 0
