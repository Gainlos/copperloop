import shutil
from pathlib import Path

import pytest

from copperloop.reserveplan import runner as r

ROOT = Path("docs/evaluation/v112")


@pytest.fixture(scope="module")
def study():
    return r.load(ROOT)[0]


@pytest.mark.parametrize(
    ("target", "old_miss"),
    [(0, 0), (25, 0), (50, 1), (75, 0), (100, 15), (150, 414), (200, 945), (250, 0)],
)
def test_same_budget(study, target, old_miss):
    left, right = [study["results"][mode]["targets"][str(target)] for mode in r.p.MODES]
    assert left["eligible"] == right["eligible"] == right["attained"]
    assert left["missed"] == old_miss == left["eligible"] - left["attained"]
    assert left["calls"] == right["calls"] == 1640375
    for item in (left, right):
        assert item["delivered"] == dict(
            escape=0, infeasible=3149, unresolved=0, **{"pass": 172467}
        )
        assert item["predicted_only"] == 0
    assert right["missed"] == 0


def test_nonzero_residual(study):
    assert study["proof"]["sessions"] == len(r.e.CHECKS) * 16 == 704
    joint = study["results"]["joint"]
    assert joint["over"] == 19 and joint["worst_error"] > 6
    assert joint["estimates"] - study["results"]["linear"]["estimates"] == 8


@pytest.mark.parametrize(("index", "target"), [(629, 50), (3307, 200)])
def test_known_misses(index, target):
    a, b = [r.inspect(ROOT, index, target, m) for m in r.p.MODES]
    assert a["reason"] == "missed_preference" and b["reason"] == "attained"
    assert a["qualified"] and b["qualified"]
    assert a["actual_mv"] < target <= b["actual_mv"] == a["audit_best_mv"]
    assert a["change_mm"] < b["change_mm"]
    for case in (a, b):
        assert len(case["session"]["events"]) == case["calls"] == 9


def test_unattainable():
    x = r.inspect(ROOT, 629, 75, "joint")
    assert x["qualified"] and x["reason"] == "unreachable_preference"
    assert x["audit_feasible"] == 4
    assert x["audit_best_mv"] == 51.88272


def test_custom():
    x = r.inspect(ROOT, 629, 51.88272, "joint")
    assert not x["studied"] and x["reason"] == "attained"


@pytest.mark.parametrize("target", [-1, float("inf"), float("nan"), None, False])
def test_invalid(target):
    with pytest.raises(ValueError, match="preference"):
        r.inspect(ROOT, 629, target, "joint")


@pytest.mark.parametrize("name", ["study.json", "protocol.json", "PLAN.md"])
def test_drift(name, tmp_path):
    root = tmp_path / "v112"
    shutil.copytree(ROOT, root)
    path = root / name
    path.write_text(path.read_text().replace("629", "630"))
    with pytest.raises(ValueError):
        r.load(root)


@pytest.mark.parametrize("value", [-1, True, 175616])
def test_bounds(value):
    with pytest.raises(ValueError, match="stock"):
        r.inspect(ROOT, value, 50, "joint")


def test_fail_closed():
    spec = r.e.inv.spec(629)
    prices = r.load(ROOT)[2]
    calls = []

    def meter(*args):
        calls.append(args)
        return [-1]

    assert r.p.execute(spec, 50, "joint", prices, meter) == {"review": True}
    assert len(calls) == 28
