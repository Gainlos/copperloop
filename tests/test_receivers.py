"""Independent recomputation, feasibility and attribution checks on the receiver cohort."""

import json
from dataclasses import replace
from itertools import product
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.functional.spec import si
from copperloop.receivers import audit, cohort, simulation, solver
from copperloop.receivers.spec import ABORT, BOARDS, PIC, VIDEO
from copperloop.sense.solver import enumerate_options, margins

ARCHIVE = Path(__file__).parents[1] / "docs/evaluation/v14"


@pytest.mark.parametrize("bench", BOARDS.values(), ids=BOARDS)
def test_public_criteria_mention_ports_but_omit_candidates(bench):
    public = bench.public()
    assert len(public["ports"]) == len(bench.branches)
    assert "choices" not in public
    assert all(
        b.series not in json.dumps(public) and b.shunt not in json.dumps(public)
        for b in bench.branches
    )
    for part in bench.circuit.parts:
        assert part.start in part.stock
        role = (
            "series_" if any(part.ref == b.series for b in bench.branches) else "shunt_"
        ) + part.ref[0]
        assert public["stock_si"][role] == {v: si(v) for v in part.stock}
    assert solver.solve(bench, "joint") != solver.solve(bench, "alternate")


def test_initial_abort_requirement_rejected_and_stock_only_expansion():
    original = json.loads((ARCHIVE / "rejected-N03.json").read_bytes())
    source = original["spec"]
    t = ABORT.circuit
    parts = []
    for part, item in zip(t.parts, source["parts"], strict=True):
        assert set(item["stock"]) <= set(part.stock)
        assert min(map(si, item["stock"])) == min(map(si, part.stock))
        assert max(map(si, item["stock"])) == max(map(si, part.stock))
        parts.append(replace(part, stock=tuple(item["stock"])))
    assert source["scenarios"] == json.loads(json.dumps(ABORT.public()["scenarios"]))
    for task, total, n, k in ((replace(t, parts=tuple(parts)), 2028, 11, 0), (t, 37925, 181, 5)):
        eq = solver._equivalent(task)
        options = enumerate_options(eq)
        _, nominal, robust = margins(eq, options)
        assert (
            len(options) == total
            and int((nominal >= 0).sum()) == n
            and int((robust >= 0).sum()) == k
        )


@pytest.mark.parametrize(
    ("bench", "local_count", "joint_count"), [(PIC, 660, 28), (VIDEO, 1664, 19)]
)
def test_three_channels_current_and_variety_are_distinct(bench, local_count, joint_count):
    viable = [solver.feasible_pairs(bench, i) for i in range(3)]
    assert len(list(product(*viable))) == local_count
    assert len(solver.ranked(bench)) == joint_count
    for kind in ("current", "part_variety"):
        q = cohort.counterexample(bench, kind)
        estimates = solver.predicted(bench, q)
        violated = {
            c.signal for (_, _, c), value in estimates.items() if not c.low <= value <= c.high
        }
        assert violated == ({"isupply"} if kind == "current" else set())
        assert (len(set(q.values())) > bench.max_labels) == (kind == "part_variety")
        assert len(estimates) == 520


def test_three_channel_deck_is_pinned_to_the_physical_edge_list():
    task = PIC.circuit
    records = {p.ref: (p.start, p.a, p.b) for p in task.parts}
    deck, probes = simulation.dc_deck(task, records)
    assert deck.count(".measure tran") == len(probes) == 520
    assert deck.count("Vdrive") == 130 * 2
    with pytest.raises(ValueError):
        simulation.dc_deck(task, {**records, "R1": ("10k", "OUT2", "VIN")})


def test_control_archive_recomputes_all_samples():
    result = audit.check(ARCHIVE / "controls")
    assert result["accepted"] and result["runs"] == 20
    assert result["distinct_designs"] == 19 and result["probes"] == 6672
    assert result["passes"] == dict(unchanged=0, local=0, joint=4, alternate=4)
    assert main(["receivers", "list"]) == 0


def test_forged_measurement_and_missing_record_rejected():
    record = json.loads((ARCHIVE / "controls" / "measurements.json").read_bytes())
    study = cohort.study()
    with pytest.raises(ValueError):
        audit.summarize(study, record[1:])
    record[2]["values"][0] = 10
    changed = audit.summarize(study, record)
    assert not changed["accepted"] and changed["rows"][2]["disagreements"]
    record[2] = {"task": "N01", "arm": "joint", "status": "runtime_error"}
    changed = audit.summarize(study, record)
    assert not changed["accepted"] and changed["counts"]["runtime_error"] == 1
    assert changed["rows"][2]["passed"] is None
