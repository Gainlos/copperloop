from copy import deepcopy
from pathlib import Path

import numpy as np
import pytest

from copperloop.holdbench import events, judge, runner, view
from copperloop.holdbench import schedule as sch
from copperloop.lampbench import deck

ROOT = Path("docs/evaluation/v94")


@pytest.fixture(scope="module")
def rows():
    return runner.load(ROOT)[1]


def test_duration_audit():
    s = runner.verify(ROOT)
    assert s["passed"] == s["cases"] == 12
    assert s["negative"] == [["contact"]] * 2
    assert s["cycles"] == 61422 and s["samples"] == 13295319
    assert s["slowest"] < 33 and s["drift"] < 0.001
    assert s["contact"] < 2.5 < 5 < s["isolated"]


@pytest.mark.parametrize("case", sch.cases())
def test_unchanged_circuit(case):
    graph = runner.previous.lamp.load(ROOT.parent / "v92")[0]["circuits"]["joint"]
    control = "isolated" if case[0] == "isolated" else "normal"
    original = deck.netlist(graph, ("joint", 12.0, 5.0, case[1], control, 50))
    revised = sch.netlist(graph, case)
    changes = [
        a.split()[0]
        for a, b in zip(original.splitlines(), revised.splitlines(), strict=True)
        if a != b
    ]
    assert changes == [b"Vrwire", b"Vext", b"Vntc", b"tran"]


def test_last_reentry(rows):
    p = deepcopy(rows[0]["phases"][0])
    out = judge.grade("open", p, False)
    p["amps"][out["index"]] = [60000000, 10000000, 90000000]
    result = judge.grade("open", p, False)
    assert result["failures"] == ["deadline"] and result["remaining_us"] < 0
    p["amps"][-1] = [60000000, 10000000, 90000000]
    assert judge.grade("open", p, False)["onset_us"] is None


def test_contact_separate(rows):
    p = deepcopy(rows[0]["phases"][0])
    p["contact"] = [6000000, 5000000, 5000000]
    assert not judge.grade("open", p, False)["failures"]
    p["contact"][-1] += 1
    assert judge.grade("open", p, False)["failures"] == ["contact"]


@pytest.mark.parametrize("key", ["post", "times", "clocks", "amps", "brake"])
def test_missing_witnesses(rows, key):
    p = deepcopy(rows[1]["phases"][0])
    if key == "post":
        p[key] = 0
    if key == "times":
        p[key][1] = 20_000_000_000
    if key == "clocks":
        p[key][-1] = p[key][-2]
    if key == "amps":
        del p[key][0]
    if key == "brake":
        p[key][1] = 3_500_000
        assert judge.grade("open", p, False)["failures"] == ["logic"]
        return
    with pytest.raises(ValueError):
        judge.grade("open", p, False)


def test_unobserved_gap():
    with pytest.raises(ValueError):
        events.clock(np.array([0.0002, 1000.0, 2000.0, sch.STOP]))


def test_report(rows):
    page = view.render(rows, judge.summarize(rows))
    assert "__RECORDS__" not in page and "<script src=" not in page
    assert all(r["source"] in page for r in rows)
