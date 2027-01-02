from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.testrepair import audit, cases, experiment
from copperloop.testrepair import participant as agent
from copperloop.testrepair import runner as r

ROOT = Path("docs/evaluation/v101")


def test_population_and_budget():
    meta, buf = r.load(ROOT)
    doc = meta["results"]
    assert [doc[k]["28/nominal"]["cases"] for k in ("lever", "hub", "diagnostic")] == [512, 12, 49]
    assert doc["diagnostic"]["28/reuse8"]["pass_all"] == 41
    assert doc["diagnostic"]["28/screen8"]["pass_all"] == 31
    assert doc["diagnostic"]["28/reuse8"]["escaped"] == 0
    for rows in doc.values():
        assert rows["12/slope12"]["review"] == rows["12/slope12"]["cases"]
    diffs = [
        case[1]
        for case, t in audit.rows(buf)
        if t["28/screen8"]["answer"] != t["28/reuse8"]["answer"]
    ]
    assert len(diffs) == 11 and all(x.startswith("B05.") or x == "L118" for x in diffs)


@pytest.mark.parametrize("method", agent.ARMS)
@pytest.mark.parametrize("budget", cases.BUDGETS)
def test_examined_individually(method, budget):
    _, buf = r.load(ROOT)
    report = r.inspect(buf, "B05.512", budget, method)
    assert report["grade"]["cost"] == len(report["steps"]) <= budget


@pytest.mark.parametrize(
    "bad", ("repeat", "unknown", "level", "measured", "limit", "not_checked", "forged")
)
def test_ineligible(bad):
    case = next(x for x in cases.benchmark() if x[1] == "L177")
    row = deepcopy(experiment.simulate(case, "screen8", 12))
    if bad == "repeat":
        row["events"][1] = row["events"][0]
    if bad == "unknown":
        row["events"][1][1][1] = 2
    if bad == "level":
        row["events"][0][0][1] = True
    if bad == "measured":
        row["events"][0][2][0] += 1
    if bad == "limit":
        row["events"] *= 2
    if bad == "not_checked":
        row["events"].pop()
    if bad == "forged":
        row["answer"]["levels"] = [4, 5, 7]
    with pytest.raises(ValueError):
        audit.grade(case, row, "screen8", 12)


def test_budget_window():
    from copperloop.testrepair import border

    result = border.verify(ROOT, b"", r.EXTENSION, False)
    stats = result["group"]["diagnostic"]
    assert [
        (stats[str(n)]["screen8_pass"], stats[str(n)]["reuse8_pass"]) for n in (26, 27, 28, 29)
    ] == [(31, 31), (31, 41), (31, 41), (42, 42)]
    assert all(
        v["costs"] == [29, 27] and v["answers"][0] == v["answers"][1]
        for v in result["changed"].values()
    )
