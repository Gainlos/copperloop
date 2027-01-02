from itertools import combinations
from pathlib import Path

import numpy as np
import pytest

from copperloop.stresstest import audit
from copperloop.stresstest import participant as agent
from copperloop.stresstest import runner as r
from copperloop.stresstest import study as s

ROOT = Path("docs/evaluation/v99")


def test_orthogonal():
    table = agent.pairs(9)
    assert len(set(table)) == 16
    for a, b in combinations(range(9), 2):
        assert all(
            sum(x[a] == i and x[b] == j for x in table) == 4 for i in (-1, 1) for j in (-1, 1)
        )


def test_order():
    assert len(s.ORDER) == 64 and len(set(map(tuple, s.ORDER))) == 64
    assert all(len(set(i)) == 16 for i in s.ORDER)
    assert s.ORDER[0] == [s.CORNERS.index(x) for x in agent.sample(9)]


def test_scope():
    cases = list(s.population())
    assert len(cases) == len({k for f, k, d in cases}) == 9848
    assert sum(t[0] == "lever" for t in cases) == 512
    assert all(len(x) == 9 for x in s.CORNERS)


@pytest.mark.parametrize("arm", agent.ARMS)
def test_budget(arm):
    def read(x):
        return [1.5 + x[2] - x[7], 0.01 + x[3]]

    t = s.run_client(read, arm)
    assert len(set(t["points"])) == 16 and s.ORIGIN not in t["points"]
    assert all(i is not None for i in t["first"])


@pytest.mark.parametrize("arm,width", (("sample", 8), ("adaptive", 10), ("oracle", 9)))
def test_invalid(arm, width):
    with pytest.raises(ValueError):
        agent.plan(arm, width, [1], lambda x: [1])


def test_saved():
    doc, blob = r.load(ROOT)
    m = doc["results"]["hub"]["arms"]
    assert m["sample"]["0"]["escaped"] == 49 and m["sample"]["0"]["released"] == 193
    assert m["orthogonal"]["16"]["missed"] == 10 and m["orthogonal"]["16"]["escaped"] == 0
    assert m["adaptive"]["8"]["escaped"] == 22 and m["adaptive"]["12"]["missed"] == 0
    example = r.inspect(blob, "B03.022")
    (fault,) = example["failures"]
    assert fault["nominal"] > 0 and fault["worst"] < 0
    assert fault["observed"] == dict(sample=None, orthogonal=7, adaptive=10)
    assert fault["requirement"] == "short"


def test_interpretation():
    truth = np.array([[False, False], [True, False], [True, True], [False, False]])
    selected = np.array([[True, False], [False, False], [True, False], [False, False]])
    out = audit.counts(truth, selected, ["one", "two"])
    assert out["escaped"] == out["false_alarm"] == out["false_reject"] == 1
    assert out["violations"] == 3 and out["missed"] == 2 and out["released"] == 2


def test_input_drift():
    row = s.evaluate(next(s.population()))
    row["trials"]["adaptive"]["first"][0] = 13
    with pytest.raises(ValueError):
        audit.verify(row)
    with pytest.raises(ValueError):
        audit.inspect(row)
