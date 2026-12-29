import json
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.eco.paired import fallback, recovery, study

DOC = Path(__file__).resolve().parents[1] / "docs/eco"


def read(path):
    return json.loads((DOC / path).read_bytes())


def orbit():
    case = read("recovery/summary.json")["cases"]["E12"]
    batch = case["rows"][0]["probes"][0]
    return case["view"], dict(search=batch["search"], **batch["reply"])


def test_offline_recovery_report(tmp_path, monkeypatch):
    def fail(*a, **kw):
        pytest.fail("Report must not call the router or model")

    monkeypatch.setattr(study, "session", fail)
    monkeypatch.setattr(recovery, "replay_case", fail)
    monkeypatch.setattr(recovery, "export", fail)
    assert main(["eco", "report", str(DOC / "recovery/summary.json"), "--out", str(tmp_path)]) == 0
    (root,) = tmp_path.glob("bench-*")
    stats = json.loads((root / "statistics.json").read_bytes())
    assert stats == read("recovery/statistics.json")
    assert [stats["totals"][a]["passed"] for a in recovery.ARMS] == [7, 9, 9]
    assert [stats["blocked"][a]["attempts"] for a in recovery.ARMS] == [0, 4, 4]
    assert set(stats["boards"]) == {"E10", "E11", "E12"}
    for d in (root, *(root / k for k in stats["boards"])):
        html = (d / "index.html").read_text()
        assert all(x not in html for x in ("__DATA__", "__PAIRED_OVERVIEW__", "__PAIR_PLOT__"))


def test_same_probes_and_control_as_published_studies():
    previous = read("transfer/summary.json")["cases"]
    previous["E10"] = read("search/summary.json")
    for key, c in read("recovery/summary.json")["cases"].items():
        assert c["view"] == previous[key]["view"]
        controls = [r for r in previous[key]["rows"] if r["arm"] == "solver"]
        for row in c["rows"]:
            control = controls[row["repeat"] - 1]
            assert row["probes"] == control["probes"]
            if control["attempts"] or row["arm"] == "solver":
                assert row["attempts"] == control["attempts"]
                assert row["replies"] == control["replies"]


def test_all_blocked_recovery_uses_an_unprobed_pair():
    view, batch = orbit()
    assert fallback.choose(view, batch, "solver") == dict(reason="stop", proposal=None)
    blind = fallback.choose(view, batch, "blind")
    rescue = fallback.choose(view, batch, "rescue")
    assert 0 < rescue["reranked"] < blind["reranked"]
    assert len(rescue["excluded"]) == 4
    for p in (blind, rescue):
        assert p["reason"] == "extrapolate"
        assert all(
            any(p["proposal"][k] != c[k] for k in ("a", "b")) for c in batch["search"]["choices"]
        )


def test_movable_conflicts_do_not_blacklist_an_individual_part(monkeypatch):
    view, batch = orbit()
    batch["placement_problems"] = [dict(overlaps=[["R4", "R5"]])] * 6
    monkeypatch.setattr(fallback, "pairs", lambda *_: iter(()))
    choice = fallback.choose(view, batch, "rescue")
    assert choice == dict(reason="exhausted", excluded=[], reranked=0, proposal=None)
    batch["placement_problems"][0] = {}
    assert fallback.choose(view, batch, "rescue") == fallback.choose(view, batch, "solver")


@pytest.mark.parametrize(
    "what", ["probe", "policy", "model", "slot", "skip", "proposal", "retry", "advice", "extra"]
)
def test_audit_rejects_changed_recovery(what):
    data = read("recovery/summary.json")
    data["design"]["cases"] = ["E12"]
    data["cases"] = {"E12": data["cases"]["E12"]}
    rows = data["cases"]["E12"]["rows"]
    row = rows[2]
    if what == "probe":
        row["probes"][0]["reply"]["placement_problems"][0]["overlaps"][0][1] = "D99"
    if what == "policy":
        data["design"]["fallback"] = "0" * 64
    if what == "model":
        data["model"] = "deepseek:other"
    if what == "slot":
        rows.reverse()
    if what == "skip":
        rows[2] = dict(rows[0], arm="rescue")
    if what == "proposal":
        row["attempts"][0]["proposal"]["order"].reverse()
    if what == "retry":
        row["events"].insert(2, ["submit_pair", "retry"])
    if what == "advice":
        row["replies"][0]["advice"]["proposal"]["order"].reverse()
    if what == "extra":
        row["probes"] *= 2
    with pytest.raises(ValueError):
        recovery.audit(data)
