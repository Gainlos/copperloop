import io
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.biaslab import analytic, cases, ingest, readout, runner, spice
from copperloop.blind.workorder import digest

D = Path(__file__).resolve().parents[1] / "docs/evaluation/v83"


@pytest.fixture(scope="module")
def capture():
    return runner.load(D)


def test_archive(capture):
    record, doc = capture
    assert record["driver"] == digest((D.parents[2] / "ci/hub_bias.py").read_bytes())
    stats = readout.summary(doc)
    assert stats == record["summary"]
    assert stats["scenarios"]["remove"]["over_5"] == 12
    assert stats["scenarios"]["release"]["in_window_25"] == 30
    assert stats["scenarios"]["held"]["faults_as_clear"] == 0
    assert stats["peak_delta_uv"] < 100 and stats["decision_flips"] == 0


@pytest.mark.parametrize("index", [0, 2, 6, 8, 36, 42, 72, 107])
def test_trace(capture, index):
    _, doc = capture
    sample = runner.inspect(doc, index, 5)
    assert len(sample["samples"]) == 500
    case = cases.cases()[index]
    state = analytic.pole(doc["network"]["values"], case)
    assert sample["outcome"]["shed_5"] == (analytic.deadline(state) <= 5000)
    assert sample["outcome"]["out_5_uv"] == sample["samples"][99][1]
    assert sample["samples"][-1][0] == 25000


def test_sweep(capture):
    _, doc = capture
    _, _, stats = readout.grid(doc)
    assert all((s["extra_nf"] == 2000) != s["shed_5"] for s in stats if s["mode"] == "remove")
    assert stats[6]["first_window_us"] == 2450 and not stats[6]["stable_from_us"]
    assert stats[36]["first_window_us"] == 850 and stats[42]["first_window_us"] is None
    assert not any(s["window_5"] for s in stats if s["mode"] == "held")
    assert not any(s["step_flip"] for s in stats)


@pytest.mark.parametrize("kind", ["length", "deck", "nan", "wave", "count"])
def test_corruption(capture, kind):
    _, doc = capture
    chunk = deepcopy(doc["results"]["grid"]["10"][0])
    if kind == "length":
        chunk["batch"][0].pop()
    if kind == "deck":
        chunk["deck"] = "a" * 64
    if kind == "nan":
        chunk["batch"][0][12][0] = float("nan")
    if kind == "wave":
        chunk["batch"][0][-1][0] += 1100
    if kind == "count":
        chunk["batch"].pop()
    with pytest.raises(ValueError):
        readout.validate(doc["network"]["values"], cases.cases()[:9], 10, chunk)


@pytest.mark.parametrize("problem", [".END", "1u\n.include x", "-2", "nan", "0x1", "1e16"])
def test_injection(capture, problem):
    _, doc = capture
    spec = {**doc["network"]["values"], "C20": problem}
    with pytest.raises(ValueError):
        spice.deck(spec, cases.controls(), 5)
    with pytest.raises(ValueError):
        ingest.value(problem)


def test_malformed():
    for text in [
        "time v\n",
        "time o s l h\n1 2 3 4 5\n",
        "time o s l h\n0 1 2 3 nan\n",
        "time o s l h\n0 1 2 3 4\n0 1 2 3 4\n",
    ]:
        with pytest.raises(ValueError):
            spice.sample(io.StringIO(text), ["o", "s", "l", "h"])


def test_window_edges():
    assert not readout.flags([0, 40, 40, 50])
    assert not readout.flags([0, 50, 40, 50])
    assert readout.flags([0, 49, 40, 50])
    assert readout.flags([0, 1, 40, 50], reverse=True)


def test_deadline():
    assert analytic.deadline({"initial_v": 5, "steady_v": 0.51}) is None


def test_unknown(capture):
    with pytest.raises(ValueError):
        runner.inspect(capture[1], 108, 5)
    with pytest.raises(ValueError):
        runner.inspect(capture[1], 0, 3)
