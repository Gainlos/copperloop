"""Independent algebra, matching, abstentions and public-only replay."""

from copy import deepcopy
from decimal import Decimal as D
from pathlib import Path

import pytest

from copperloop.adjudication import controls, decision, rc, study
from copperloop.blind import ac
from copperloop.blind.workorder import DEV
from copperloop.budget_study import diagnostic
from copperloop.functional import spice

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/evaluation/v36"


def test_divider_and_two_capacitors():
    div = rc.sweep(controls.task_for(0.49), *controls.DIVIDER)
    assert len(div) == 20
    assert div[0, "nominal", "out"][0] == D(".5")
    assert abs(div[0, "+-", "out"][0] - D(1000) / 2010) < D("1e-27")
    caps = rc.sweep(controls.task_for(0.25, True), *controls.SERIES)
    x = D("0.0000000045") * 10000 * 1000 * rc.TAU
    assert abs(min(p[0] for p in caps.values()) - x / (1 + x * x).sqrt()) < D("1e-26")
    assert len(caps) == 36


def test_negative_drives_and_diff():
    graph = dict(R1=["VIN", "OUT"], R2=["A", "OUT"])
    case = {"hz": 1000, "vin": -1, "aux": 1, "load": 1000}
    v = rc.solve("mix", case, graph, dict(R1=D(1000), R2=D(1000)))
    assert v == dict(out=0, a=1, diff=1)
    split = rc.solve(
        "split", case | dict(aux=1000), *(controls.DIVIDER[0], dict(R1=D(1000), R2=D(1000)))
    )
    assert split == dict(a=D(".5"), out=D(".5"), diff=0)


@pytest.mark.parametrize("label", ["1u", "0n", "-5k", "10n EXTRA", "1R"])
def test_reject_unsupported_part(label):
    with pytest.raises(ValueError):
        rc.values({"C1": label}, [1])


def test_unsupported_disconnected_ac_subgraph():
    # The frozen four-terminal carrier has only one optional node. An
    # additional floating island would need an out-of-domain terminal.
    with pytest.raises(ValueError, match="invalid_branch"):
        rc.solve("bridge", DEV["cases"][0], dict(C1=["B", "ISLAND"]), dict(C1=D("1e-9")))
    with pytest.raises(ValueError, match="unreferenced_ac_node"):
        rc.Complex(D(1)) / rc.Complex()


def test_compare_named_axes_not_predictions():
    graph = {(0, "nominal", "out"): (D(".5"), D(0), D(".7"))}
    q = {"cl0": (0, "nominal", "out", 0, 0.7, 999)}
    assert decision.compare(graph, q, {"cl0": 0.5}) == set()
    with pytest.raises(ValueError, match="independent_disagreement"):
        decision.compare(graph, q, {"cl0": 0.49})
    with pytest.raises(ValueError, match="probe_identity"):
        decision.compare(graph, {"cl0": (0, "nominal", "out", 0, 0.8, 0.5)}, {"cl0": 0.5})
    with pytest.raises(ValueError, match="inventory"):
        decision.compare(graph, q, {})


def test_boundary_and_disagreement():
    q = {"cl0": (0, "nominal", "out", 0, 0.5, 0.5)}

    def compare(exact, value):
        return decision.compare(
            {(0, "nominal", "out"): (D(exact), D(0), D(".5"))}, q, {"cl0": value}
        )

    assert compare("0", 0) == set()
    with pytest.raises(ValueError, match="near_threshold"):
        compare(".5", 0.5)
    with pytest.raises(ValueError, match="independent_disagreement"):
        compare(".4999999999", 0.5000000001)


def test_repeat_or_shunt_can_only_veto(monkeypatch):
    task = controls.task_for(0.25, True)
    deck, queries = ac.deck(task, *controls.SERIES)
    log = "\n".join(f"{key} = {q[-1]}" for key, q in queries.items())
    warn = "Warning: singular matrix:  check node b_0_0\n" + log

    def run():
        return decision.assess(task, *controls.SERIES, deck.encode(), warn, "runtime_error")

    def broken(text):
        raise spice.SimulatorError("ngspice_timeout")

    monkeypatch.setattr(diagnostic, "simulate", broken)
    assert run()["reason"] == "ngspice_timeout"
    for index in (1, 2):
        sequence = [warn, log, log]
        sequence[index] = "cl0 = 0.0\n" + log.split("\n", 1)[1]
        replies = iter(sequence)
        monkeypatch.setattr(diagnostic, "simulate", lambda _, replies=replies: next(replies))
        assert run()["reason"] == "shunt_crossing"
    monkeypatch.setattr(diagnostic, "simulate", lambda _: log)
    assert run()["reason"] == "no_known_singularity"


def test_no_rescue_for_native_failures(tmp_path):
    for status in decision.PRESERVE:
        result = decision.evaluate(DEV, dict(artifacts={}, status=status), tmp_path)
        assert result["shadow"] == status
    r = dict(artifacts={}, status="runtime_error", reason="ngspice_exit")
    assert decision.evaluate(DEV, r, tmp_path)["shadow"] == "unresolved"
    (tmp_path / "ac.log").write_text("changed")
    with pytest.raises(ValueError, match="changed_native_files"):
        decision.evaluate(DEV, r, tmp_path)


def test_public_v36_records():
    data = study.check(ARCHIVE)
    assert len(data["pairs"]) == 71
    assert sum(data["transitions"]["controls"].values()) == 12
    assert sum(r["original"] == "runtime_error" for r in data["pairs"]) == 7
    assert sum(r["original"] == "physical_failure" for r in data["pairs"]) == 3
    for status, field, value in (
        ("physical_failure", "shadow", "pass"),
        ("runtime_error", "points", 1),
        ("pass", "delivery", ""),
    ):
        edited = deepcopy(data)
        row = next(r for r in edited["pairs"] if r["original"] == status)
        row[field] = value
        edited["transitions"] = study.aggregate(edited["pairs"])
        with pytest.raises(ValueError):
            study.validate(ARCHIVE, edited)
