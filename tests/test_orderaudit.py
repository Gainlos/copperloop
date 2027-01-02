import gzip
import shutil
from pathlib import Path

import numpy as np
import pytest

from copperloop.orderaudit import compute, direct
from copperloop.orderaudit import model as m
from copperloop.orderaudit import runner as r

BASE = Path("docs/evaluation/v103")


@pytest.fixture(scope="module")
def study():
    return r.load(BASE)


def test_exact(study):
    out = r.check(BASE)
    assert out["orders"] == 40320 and out["cases"] == 573
    assert not out["reran_program"] and out["original_runs"] == 51570
    assert out["summary"]["diagnostic"]["28"] == dict(
        mean=1.885714, improved=8064, worse=0, missed=0
    )
    assert {k: v["cases"] for k, v in study[0]["summary"].items()} == dict(
        hub=12, lever=512, diagnostic=49
    )
    for v in study[0]["summary"].values():
        for col in v["results"].values():
            assert col["improved"] + col["worse"] + col["tied"] == 40320
            for sub in (k for k in col.values() if isinstance(k, dict)):
                assert sum(sub["histogram"].values()) == 40320
            assert col["lost"]["max"] == col["new_errors"]["max"] == 0


@pytest.mark.parametrize(
    "key,cohort", [("B05.512", "diagnostic"), ("B01.000", "hub"), ("L118", "lever")]
)
def test_cohort_and_direct_client(study, key, cohort):
    _, paths = study
    a = r.inspect(paths, key, 28, 0)
    assert a["cohort"] == cohort
    if key != "B01.000":
        assert [(v["count"], v["status"]) for v in a["results"].values()] == [
            (28, "review"),
            (27, "pass"),
        ]
    row = next(p for p in paths if p["case"][1] == key)
    for n in (338, 5509, 30004):
        for b in (26, 28, 30):
            run = direct.variant(m.ORDERS[n])
            for arm, data in r.inspect(paths, key, b, n)["results"].items():
                actual = run(row["case"], arm, b)
                assert actual["answer"] == data["choice"]
                assert [(d, tuple(p)) for d, p, _ in actual["events"]] == data["measurements"]


def test_all_signatures_against_event_projection(study):
    idx = (0, 1, 64, 2080, 8173, 15031, 28007, 40316)
    orders = np.array([m.ORDERS[i] for i in idx], dtype=np.int8)
    reps = {compute.signature(row): row for row in study[1]}
    for sig, row in reps.items():
        costs = compute.costs(sig, orders)
        for i, order in enumerate(orders):
            for j in (0, 1):
                events, answer = m.project(row, tuple(order), bool(j), 30)
                assert ("levels" in answer) == bool(costs[j, i] <= 30)
                assert len(events) == min(costs[j, i], 30)


def test_refuses_forgery(study):
    sample = study[1][:2]
    cases = [s["case"] for s in sample]
    with pytest.raises(ValueError, match="case"):
        r.restore(sample[::-1], cases)
    with pytest.raises(ValueError, match="count"):
        r.restore(sample[:1], cases)
    with pytest.raises(ValueError, match="missing path"):
        m.project(dict(steps=[]), m.ORDERS[0], True, 30)


@pytest.mark.parametrize(
    "key,b,i",
    [("L118", 31, 4), ("L118", 28, -1), ("L118", 28, 40320), ("L118", 28, True), ("fake", 28, 1)],
)
def test_reject_query(study, key, b, i):
    with pytest.raises(ValueError):
        r.inspect(study[1], key, b, i)


@pytest.mark.parametrize("file", ["study.json", "paths.json.gz", "PLAN.md"])
def test_tamper(tmp_path, file):
    target = tmp_path / "v103"
    shutil.copytree(BASE, target)
    (tmp_path / "v101").mkdir()
    shutil.copy(BASE.parent / "v101/PLAN.md", tmp_path / "v101/PLAN.md")
    p = target / file
    if file == "paths.json.gz":
        p.write_bytes(gzip.compress(b"[]"))
    elif file == "study.json":
        p.write_bytes(p.read_bytes().replace(b"1.885714", b"1.885715"))
    else:
        p.write_bytes(p.read_bytes() + b"\n")
    with pytest.raises(ValueError, match="study|archive"):
        r.load(target)
