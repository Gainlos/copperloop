import json
from pathlib import Path

import pytest

from copperloop.placement import selector as s
from copperloop.placement.repair import recover

ROOT = Path(__file__).resolve().parents[1]
DOC = ROOT / "docs/selection"


def test_bank_matches_archive_and_excludes_every_target():
    archive = json.loads((ROOT / "docs/ablation/summary.json").read_bytes())
    views = {
        p.stem: json.loads(p.read_bytes())["observation"]
        for name in ("calibration", "recovery", "ablation")
        for p in (ROOT / "docs" / name / "tasks").glob("*.json")
    }
    bank = s.build_bank(archive, views)
    for board in bank:
        train = s.training_for(board)
        assert len(train) == 3 and board not in train
        assert train == s.training_for(board, bank | {board: None})
        assert set(s.rank(train)) == set(s.MODES)
    with pytest.raises(ValueError):
        s.training_for("unknown")


def test_width_and_latest_observation(monkeypatch):
    train = {"a": [[[[0] * 8, [1, 0, 0, 0]]]]}
    view = dict(moving={}, links=[], trade=dict(profile="compact"))
    monkeypatch.setattr(s, "failures", lambda v, r: r["issues"])
    low = dict(score=0, issues=[dict(kind="blocked")])
    near = dict(score=72, issues=[])
    assert s.decide(train, view, [low])["widths"] == [32, 16]
    assert s.decide(train, view, [low, low])["widths"] == [20, 28]
    assert s.decide(train, view, [low, near])["widths"] == [36, 12]
    train["a"][0][0][1] = [0, 0, 0, 1]
    assert s.decide(train, view, [near])["widths"] == [48]


def test_invalid_beams(monkeypatch):
    from copperloop.placement import repair
    from copperloop.placement.dataset import TradeGoal

    monkeypatch.setattr(repair, "diagnose", lambda *a, **kw: {})
    for widths in ([0, 48], [1, 48], [48], [-1, 49]):
        with pytest.raises(ValueError, match="allocation"):
            recover(
                {"moving": []}, TradeGoal(scope="global", objective="shortest"), [], widths=widths
            )


def test_published_matched_trials():
    archive = json.loads((ROOT / "docs/ablation/summary.json").read_bytes())
    rows = json.loads((DOC / "summary.json").read_bytes())["rows"]
    assert len(rows) == len({(r["case"], r["index"]) for r in rows}) == 88
    for r in rows:
        key = r["case"]
        case = archive["cases"][key]
        state = case["states"][r["index"]]
        assert r["board"] == archive["protocol"]["cases"][key]["board"]
        assert r["initial"] == case["measurements"][state["start"]]["score"]
        assert r["source"] == state["source"]
        train = s.training_for(r["board"])
        fixed = s.rank(train)
        assert r["static"] == max(fixed, key=fixed.get)
        for m in ("full", "single", "original", "static"):
            assert r["scores"][m] == state["arms"][r["static"] if m == "static" else m]["score"]
        scores = [r["initial"]]
        for a in r["attempts"]:
            assert scores[-1] < 75 and sum(a["widths"]) == 48
            assert a["utilities"] == s.rank(train, a["features"])
            assert a["policy"] == max(a["utilities"], key=a["utilities"].get)
            scores.append(a["score"])
        assert len(scores) <= 3 and max(scores) == r["scores"]["adaptive"] == scores[r["selected"]]


def test_board_and_task_balance_and_ties():
    # Duplicating the identical tasks on a board does not buy a larger board weight.
    x = [0] * 8
    a = [x, [1, 0, 0, 0]]
    b = [x, [0, 1, 0, 0]]
    train = {"A": [[a, b]] * 7, "B": [[b]]}
    assert s.rank(train, x) == dict(full=0.25, latest=0.75, no_access=0, single=0)
    assert s.rank(train) == s.rank({"A": [[a, b]], "B": [[b]]})


def test_report_rebuilds_both_unseen_board_controls(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(DOC))
    import study

    data = json.loads((DOC / "summary.json").read_bytes())
    study.report(tmp_path, data)
    stats = json.loads((tmp_path / "statistics.json").read_bytes())
    assert stats == json.loads((DOC / "statistics.json").read_bytes())
    assert stats["groups"]["start"]["modes"]["adaptive"]["passed"] == 26
    assert stats["exploratory"]["policy_only"]["modes"]["adaptive"]["passed"] == 26
    assert stats["exploratory"]["budget_only"]["modes"]["adaptive"]["passed"] == 29
    html = (tmp_path / "index.html").read_text()
    payload = json.loads(
        html.split('id="report-data" type="application/json">')[1].split("</script>")[0]
    )
    assert payload["rows"] == data["rows"]
    assert payload["statistics"] == stats


@pytest.mark.parametrize(
    "field",
    [
        "fold",
        "widths",
        "anchor",
        "utilities",
        "policy",
        "grade",
        "baseline",
        "index",
        "duplicate",
        "score",
    ],
)
def test_offline_audit_rejects_invalid_evidence(monkeypatch, field):
    monkeypatch.syspath_prepend(str(DOC))
    import selection_audit
    import study

    rows = json.loads((DOC / "summary.json").read_bytes())["rows"]
    row = rows[0]
    step = row["attempts"][0]
    if field == "fold":
        row["board"] = "rp2040"
    elif field == "widths":
        step["widths"] = [24, 24]
    elif field == "anchor":
        step["anchor"] = 2
    elif field == "utilities":
        step["utilities"]["full"] += 0.25
    elif field == "policy":
        step["policy"] = "unknown"
    elif field == "grade":
        step["checks"]["proximity"] = False
    elif field == "baseline":
        row["scores"]["static"] += 1
    elif field == "index":
        row["index"] = -1
    elif field == "duplicate":
        rows[1] = row
    else:
        row["scores"]["adaptive"] += 1
    with pytest.raises(ValueError):
        selection_audit.verify(rows, *study.inputs())


def test_cli_exclusive_modes():
    from copperloop.cli import main

    assert main(["place", "solve", "missing", "--recover", "--select"]) != 0
