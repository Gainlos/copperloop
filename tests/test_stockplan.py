import shutil
from pathlib import Path

import pytest

from copperloop.stockplan import client, study, verify
from copperloop.stockplan import runner as r

BASE = Path("docs/evaluation/v109")


@pytest.fixture(scope="module")
def data():
    return r.inspect(BASE)


def test_exact_accounting(data):
    totals = data["summary"]
    assert totals["free8"]["outcomes"]["escape"] == 29
    assert totals["balanced"]["outcomes"]["escape"] == 12
    assert totals["free12"]["outcomes"]["unresolved"] == 76
    for arm in ("directed", "forecast", "minimal"):
        assert totals[arm]["outcomes"] == dict(
            zip(("pass", "escape", "unresolved", "infeasible"), (172467, 0, 0, 3149), strict=True)
        )
    assert totals["minimal"]["extra_orders"] == 0
    assert totals["minimal"]["changed"] == 72645
    assert totals["forecast"]["extra_orders"] == 101388
    assert totals["forecast"]["min_mv"] > totals["minimal"]["min_mv"]
    assert totals["forecast"]["median_mv"] > totals["minimal"]["median_mv"]
    assert totals["minimal"]["calls"] == totals["forecast"]["calls"]


def test_pair_balance():
    points = client.BALANCED
    assert len(set(points)) == 8 and {len(x) for x in points} == {9}
    assert all(sum(col) == 0 for col in zip(*points, strict=True))
    assert all(sum(x[-2:] == (p, q) for x in points) == 2 for p in (-1, 1) for q in (-1, 1))
    cols = list(zip(*points, strict=True))
    assert len(set(cols)) == 9


@pytest.mark.parametrize("arm", client.METHODS)
def test_planner_visibility(arm):
    index = 3147
    spec = study.inv.spec(index)
    all_plans = client.sequence(spec, arm)
    assert len(set(all_plans)) == 324
    for top, d in all_plans[::17]:
        points = client.points(client.model_of(spec), arm, top, d)
        assert len(set(points)) == 8 and all(v in (-1, 1) for p in points for v in p)
        center = client.predict(client.model_of(spec), top, d, -1)
        assert min(center) == pytest.approx(client.original.estimate(spec, top, d)[1], abs=1e-6)
    assert all_plans == [
        study.catalog.CHOICES[k] for k in verify.replay.selection(index, study.sequence(arm))
    ]


@pytest.mark.parametrize("idx", [3147, 1022, 3265, 15685, 140406, 106741, 34794, 15965])
def test_explain(idx, data):
    saved = next(x for x in data["examples"] if x["index"] == idx)
    for arm, v in saved["arms"].items():
        observed = verify.session(idx, arm)
        assert v["events"] == observed["events"]
        assert bool(v["final"]) == ("design" in observed["answer"])
        if v["final"]:
            assert v["final"]["topology"] == observed["answer"]["topology"]
            assert v["final"]["design"] == observed["answer"]["design"]
            assert (v["status"] == "pass") == (min(v["final"]["margins"]) >= 0)


def test_malformed_and_short_budget():
    spec = study.inv.spec(1022)
    with pytest.raises(ValueError):
        client.sequence(spec, "unknown")
    spec["budget"] = 8
    calls = []

    def reader(t, d, x):
        calls.append(x)
        return [1] * 10

    assert client.execute(spec, "directed", reader) == {"review": True}
    assert len(calls) == 8


@pytest.mark.parametrize(
    "name", ["profile.json.gz", "direct.json.gz", "study.json", "protocol.json", "PLAN.md"]
)
def test_reject_corruption(tmp_path, name):
    root = tmp_path / "v109"
    shutil.copytree(BASE, root)
    (root / name).write_bytes(b"{}")
    with pytest.raises(ValueError):
        r.load(root)
