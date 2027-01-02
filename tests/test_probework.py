from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.probework import instrument, projects, transport
from copperloop.probework import runner as r

FOLDER = Path("docs/evaluation/v100")


def test_contract():
    spec = r.protocol(FOLDER)
    assert (
        len(spec["inputs"]) == 12
        and len(set(r.pin(x["files"]) for x in spec["inputs"].values())) == 11
    )
    assert all(r.pin(v["case"]) == r.pin(projects.CASES[k]) for k, v in spec["inputs"].items())


def test_frozen():
    _, m, _ = r.load(FOLDER)
    assert m["driver"] == r.digest(Path("ci/probework.py").read_bytes())
    result = r.check(FOLDER)
    assert (
        result["attempts"] == result["complete"] == 72
        and result["calls"] == 1296
        and result["repeated"] == 36
    )
    for g in result["batches"]:
        assert [k for k, x in g.items() if x["escaped"]] == ["B03.022-sample"]
        assert g["B03.022-adaptive"]["first"][3] == 10
        assert g["B03.022-orthogonal"]["first"][3] == 7


@pytest.mark.parametrize(
    "point", ([True] + [0] * 8, [0] * 9, [1] * 8, [2] * 9, "invalid", [0.0] * 9)
)
def test_reject_invalid(point):
    s = instrument.Service(projects.CASES["L177"])
    s.ask("specification", {})
    with pytest.raises(ValueError):
        s.ask("measure", {"point": point})
    assert len(s.ledger) == 1


def test_no_unmeasured_claims():
    s = instrument.Service(projects.CASES["L177"])
    with pytest.raises(ValueError):
        s.ask("measure", {"point": [1] * 9})
    s.ask("specification", {})
    with pytest.raises(ValueError):
        s.ask("specification", {})
    with pytest.raises(ValueError):
        s.ask("conclude", {"violations": []})
    for x in transport.client.pairs(9):
        s.ask("measure", {"point": list(x)})
    with pytest.raises(ValueError):
        s.ask("measure", {"point": [0] * 8 + [-1]})
    with pytest.raises(ValueError):
        s.ask("conclude", {"violations": [0]})
    s.ask("conclude", {"violations": []})
    with pytest.raises(ValueError):
        s.ask("conclude", {"violations": []})


@pytest.mark.parametrize(
    "k", ("phase", "uid", "evidence", "packets", "sizes", "report", "queries", "duration")
)
def test_no_substitution(k):
    _, _, sessions = r.load(FOLDER)
    row = deepcopy(sessions[0]["B03.022-adaptive"])
    channel = row["transport"]
    if k == "phase":
        channel["trace"]["phase"] = "session"
    if k == "uid":
        channel["environment"]["uid"] = 0
    if k == "evidence":
        row["ledger"][1]["reply"]["margins"][0] += 1
    if k == "packets":
        channel["packets"].pop()
    if k == "sizes":
        channel["trace"]["sent"][0] += 1
    if k == "report":
        channel["submission"]["violations"] = []
    if k == "queries":
        channel["queries"][0]["size"] += 1
    if k == "duration":
        row["elapsed_ms"] = -1
    with pytest.raises(ValueError):
        transport.replay(row, projects.CASES["B03.022"], "adaptive")


def test_timeout():
    row = dict(transport=dict(trace={}, issue="timeout"), ledger=[], elapsed_ms=120000)
    result = transport.replay(row, projects.CASES["L168"], "adaptive")
    assert result["status"] == "timeout" and not result["calls"]
