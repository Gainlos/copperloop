import json
import shutil
from pathlib import Path

import pytest

from copperloop.netsearch import grade, instrument, participant, trials
from copperloop.netsearch import inventory as inv
from copperloop.netsearch import runner as r
from copperloop.netwindow import analytic

BASE = Path("docs/evaluation/v106")


@pytest.fixture(scope="module")
def archive():
    meta, data = r.load(BASE)
    return meta["summary"], data, r.reference.load(BASE.parent / "v104")[1]


def test_census(archive):
    summary, data, table = archive
    rows = inv.feasible(table)
    assert inv.SIZE == 56**3
    assert inv.selected()[:8] == (134578, 174180, 48045, 147844, 155829, 30079, 55998, 106741)
    assert len(set(inv.selected())) == 256
    assert inv.census(rows) == summary["census"]
    assert summary["census"]["all"]["feasible_at_most"] == [99822, 166246, 172467, 172467]
    assert summary["census"]["sample"]["groups"] == dict(stock=138, rewire=116, impossible=2)
    assert all(rows[i, -1] == 0 for i in (65714, 171920))
    assert rows[106741, :].tolist()[:2] == [0, 0]
    assert ((rows[:, 2] > 0) == (rows[:, 3] > 0)).all()
    assert (rows[:, 3] > rows[:, 2]).any()
    assert r.pin(grade.report(data, table, False)) == r.pin(summary)


@pytest.mark.parametrize("idx", [-1, 56**3, True, 4.0, None])
def test_reject_index(idx):
    with pytest.raises(ValueError):
        inv.decode(idx)


@pytest.mark.parametrize("idx", [134578, 140406, 106741, 65714])
def test_nominal_prediction_and_client(archive, idx):
    spec = inv.spec(idx)
    for arm in inv.ARMS:
        assert trials.trial(idx, arm) == archive[1][str(idx)][arm]
    proposals = participant.plans(spec, "free8")
    assert len(proposals) == 324 and len(set(proposals)) == 324
    for top, d in proposals[::7]:
        valid, v = participant.estimate(spec, top, d)
        truth = analytic.sample(d, *top, [0] * 9)
        assert valid == (min(truth[7:]) >= 0)
        assert v == pytest.approx(min(truth[:7]), abs=1.01e-6)


def test_extra_measurements_can_block_completion(archive):
    summary, data, table = archive
    assert summary["comparisons"]["free8/free12"]["lost"] == ["140406"]
    quick = grade.explain(data, table, 140406, "free8")["result"]
    long = grade.explain(data, table, 140406, "free12")["result"]
    assert quick["status"] == "pass" and quick["calls"] == 15
    assert long["status"] == "unresolved" and long["budget_exhausted"]
    assert [i + 1 for i, r in enumerate(data["140406"]["free12"]["events"]) if min(r[3]) < 0] == [
        11,
        22,
    ]
    assert [i + 1 for i, r in enumerate(data["140406"]["free8"]["events"]) if min(r[3]) < 0] == [
        3,
        6,
    ]


def test_unusable_does_not_mean_review(archive):
    summary = archive[0]["summary"]
    assert summary["first"]["all"]["outcomes"] == {
        "escape": 39,
        "pass": 110,
        "unresolved": 105,
        "infeasible": 2,
    }
    assert summary["fixed8"]["all"]["outcomes"]["escape"] == 6
    assert summary["free8"]["rewire"]["outcomes"] == {"pass": 116}
    assert summary["free8"]["all"]["outcomes"] == {"pass": 254, "infeasible": 2}
    assert summary["fixed12"]["all"]["outcomes"] == {
        "pass": 138,
        "unresolved": 116,
        "infeasible": 2,
    }


def setup_order():
    svc = instrument.Service(inv.selected()[0])
    spec = svc.ask("order", {})
    top, design = participant.plans(spec, "free8")[0]
    return svc, dict(topology=list(top), design=list(design))


@pytest.mark.parametrize(
    "flaw",
    (
        "again",
        "outside",
        "fake_net",
        "float",
        "bool",
        "axis",
        "short",
        "missing",
        "extra",
        "submit",
        "review",
    ),
)
def test_evidence_gate(flaw):
    service, choice = setup_order()
    args = dict(**choice, point=[0] * 9)
    name = "measure"
    if flaw == "again":
        name, args = "order", {}
    if flaw == "outside":
        args["design"][0] = next(v for v in inv.f.FEED if v not in service.spec["stock"][0])
    if flaw == "fake_net":
        args["topology"][2] = "HIGH"
    if flaw == "float":
        args["design"][0] *= 1.0
    if flaw == "bool":
        args["point"][0] = True
    if flaw == "axis":
        args["point"][1] = -2
    if flaw == "short":
        args["point"].pop()
    if flaw == "missing":
        args["point"][1] = 1
    if flaw == "extra":
        args.update(extra=1)
    if flaw == "submit":
        name, args = "submit", choice
    if flaw == "review":
        name, args = "review", {"review": True}
    with pytest.raises(ValueError):
        service.ask(name, args)
    assert len(service.ledger) == 1 and not service.seen


def test_limit_duplicate_and_close():
    svc, choice = setup_order()
    req = dict(**choice, point=[0] * 9)
    svc.ask("measure", req)
    with pytest.raises(ValueError):
        svc.ask("measure", req)
    for n in range(27):
        svc.ask("measure", dict(**choice, point=[1 if n >> j & 1 else -1 for j in range(9)]))
    with pytest.raises(ValueError):
        svc.ask("measure", dict(**choice, point=[1] * 9))
    svc.ask("review", dict(review=True))
    with pytest.raises(ValueError):
        svc.ask("submit", choice)


def test_reject_changing_observed_or_answer(archive):
    _, data, table = archive
    row = json.loads(json.dumps(data["140406"]["free8"]))
    grades = inv.lookup(table)
    counts = inv.brute(140406, grades)
    row["events"][-1][3][0] += 1
    with pytest.raises(ValueError, match="client"):
        grade.assess(140406, "free8", row, grades, counts, True)
    row["events"].pop()
    with pytest.raises(ValueError, match="evidence"):
        grade.assess(140406, "free8", row, grades, counts, False)


@pytest.mark.parametrize("file", ["sessions.json.gz", "PLAN.md", "protocol.json", "study.json"])
def test_reject_changed_capture(tmp_path, file):
    current = tmp_path / "current"
    shutil.copytree(BASE, current)
    (current / file).write_bytes(b"{}")
    with pytest.raises(ValueError):
        r.load(current)
