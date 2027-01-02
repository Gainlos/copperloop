import copy
import gzip
import shutil
from pathlib import Path

import numpy as np
import pytest

from copperloop.netwindow import audit, bench, nodes
from copperloop.netwindow import runner as r

DIR = Path("docs/evaluation/v104")


@pytest.fixture(scope="module")
def evidence():
    return r.load(DIR)


def test_census(evidence):
    doc, table = evidence
    summary = r.summary(doc)
    assert summary["combinations"] == 6144
    assert summary["corners"] == 25165824 and summary["passed"] == 268
    assert summary["readings_per_batch"] == 266240
    assert summary["max_nv"] < 1 and summary["max_na"] < 1
    assert not summary["reran_ngspice"]
    assert [n["qualified"] for n in doc["networks"]] == [27, 17, 1, 0, 103, 95, 12, 8, 3, 2, 0, 0]
    assert r.pin(audit.census()) == r.pin(table)


@pytest.mark.parametrize("index", range(1, 13))
def test_readings(evidence, index):
    doc, table = evidence
    example = r.inspect(table, index, None)
    saved = doc["observations"][index - 1]
    assert example["failures"] == saved["failures"]
    assert bool(example["failures"]) == (index in (4, 11, 12))
    for name, place in example["points"].items():
        point = nodes.inspect(example["resistors_ohm"], example["topology"], place)
        assert abs(point["margins"][name] - example["margins"][name]) <= 1.01e-6
        q = place // 8
        signs = [1 if (q >> j) & 1 else -1 for j in (6, 5, 4, 3, 2, 1, 0, 7, 8)]
        assert audit.analytic.sample(example["resistors_ohm"], *example["topology"], signs)[
            nodes.f.LABELS.index(name)
        ] == pytest.approx(example["margins"][name], abs=1.01e-6)


def test_pin_current_control(evidence):
    out = r.inspect(evidence[1], 1, [2230, 22000, 6040])
    assert out["failures"] == ["contact"]
    p = out["points"]["contact"]
    case = r.inspect(evidence[1], 1, [2230, 22000, 6040], p)
    assert case["sample"]["contact"] == "short"
    assert case["sample"]["readings"]["connector_a"] > 0.0057


def test_coincident_legs():
    # Two distinct resistors in parallel are both stamped.
    _, _, lo, hi, _ = nodes.raw([6040, 82000, 43200], ["HIGH", "LOW", "V5"])[0, 0]
    assert lo / 6040 == pytest.approx((hi - lo) * (1 / 82000 + 1 / 6040))
    assert (4.75 - hi) / 43200 == pytest.approx(lo / 6040)
    snippet = bench.deck(list(nodes.f.corners([6040, 82000, 43200]))[:1], ["HIGH", "LOW", "V5"])[0]
    assert b"R4_0 h0 l0" in snippet and b"R7_0 h0 l0" in snippet


@pytest.mark.parametrize(
    "mode", ("wrong", "float", "count", "open", "index", "range", "bool", "duplicate")
)
def test_bad_request(evidence, mode):
    with pytest.raises(ValueError):
        if mode == "index":
            r.inspect(evidence[1], 0, None)
        elif mode == "range":
            r.inspect(evidence[1], 1, None, 4096)
        elif mode == "bool":
            r.inspect(evidence[1], 1, None, False)
        elif mode == "open":
            nodes.validate([6040, 82000, 43200], ["V5", "OPEN", "V5"])
        elif mode == "duplicate":
            nodes.validate([6040, 82000, 43200], ["V5", "GND", "HIGH"])
        else:
            r.inspect(
                evidence[1],
                1,
                {"wrong": [6041, 82000, 43200], "float": [6040.0, 82000, 43200], "count": [6040]}[
                    mode
                ],
            )


@pytest.mark.parametrize("issue", ("deck", "reading", "len", "trial", "sweep"))
def test_reject_bad_simulation(evidence, issue):
    data = r.parse(gzip.decompress((DIR / "points.json.gz").read_bytes()))[:1]
    jobs = evidence[0]["jobs"][:1]
    first = data[0]["groups"][0]
    if issue == "deck":
        first["deck"] = "0" * 64
    if issue == "reading":
        first["nano"][1][4] += 4
    if issue == "len":
        data[0]["groups"].pop()
    if issue == "trial":
        data[0]["topology"][0] = "HIGH"
    if issue == "sweep":
        first["nano"].reverse()
    with pytest.raises(ValueError):
        audit.validate_samples(jobs, data)


def test_tamper_grid(evidence):
    table = copy.deepcopy(evidence[1])
    table["networks"][0]["choices"][0][2][0] = 4096
    with pytest.raises(ValueError):
        audit.inspect_table(table)


@pytest.mark.parametrize("name", ("PLAN.md", "points.json.gz", "circuits.json.gz", "study.json"))
def test_bad_snapshot(tmp_path, name):
    copydir = tmp_path / "copy"
    shutil.copytree(DIR, copydir)
    (copydir / name).write_bytes(b"{}")
    with pytest.raises(ValueError):
        r.load(copydir)


def test_short_and_open():
    vals = nodes.raw([4930, 19100, 10700], ["HIGH", "GND", "V5"])
    assert np.max(abs(vals[:, 4::8, 4])) < 1e-12
    assert np.max(abs(vals[:, 5::8, 0])) < 1e-12
