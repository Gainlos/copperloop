import gzip
import shutil
from pathlib import Path

import numpy as np
import pytest

from copperloop.blind.workorder import parse
from copperloop.railbench import circuit, engine, judge, replay, runner

ROOT = Path("docs/evaluation/v96")


def test_archive():
    s = runner.verify(ROOT)
    assert s["cases"] == 120 and s["windows"] == 54000 and s["disagree"] == 0
    assert [r["paired"] for r in s["candidates"]] == [24, 24, 30, 30]
    assert s["selected"] == [51000, 2200]
    assert s["candidates"][-1]["meets"] == [30, 26]
    assert s["worst_error_uj"] < 0.1


@pytest.mark.parametrize("profile", list(circuit.CONDITIONS))
def test_operating_point(profile):
    vin = [circuit.rail(v, profile) for v in (36, 45, 54)]
    assert 20 < vin[0] < vin[1] < vin[2] < 54


@pytest.mark.parametrize("key", ["trace", "net", "micro", "mutation"])
def test_mutated_receipt(key):
    record = runner.load(ROOT)[0]["reports"]
    record[-1][key] = record[3][key] if key != "trace" else "0"
    if key == "micro":
        record[-1][key] = [0] * 5
    with pytest.raises(ValueError):
        judge.replay_gate(record)


def test_tampered_window():
    row = parse(gzip.decompress(runner.load(ROOT)[1]))[-1]
    row["windows"][220][5:8] = [11.0, 11.2, 11.3]
    assert "12V" in judge.assess(row)["failures"]
    row["windows"][0][1] = 12
    with pytest.raises(ValueError, match="time"):
        judge.assess(row)


def test_reject_invalid():
    with pytest.raises(ValueError):
        replay.compare({}, b"time\n0 0")
    with pytest.raises(ValueError):
        engine.convert([b"X nan"])
    with pytest.raises(ValueError):
        circuit.params((51000, 2200, "nominal", 45, 8), 0)


@pytest.mark.skipif(not shutil.which("cc"), reason="C11 required for midpoint solver")
def test_native_and_bad_feedback(tmp_path):
    binary = engine.compile_local(tmp_path)
    neg = runner.negative(binary)
    assert neg["failures"] == ["12V"]
    record = engine.simulate(binary, (51000, 2200, "nominal", 45, 8), 10, 1)
    assert not judge.assess(record)["failures"]
    assert np.allclose(np.diff(np.array(record["trace"])[:, 0]), 0.01)
    assert replay.deck(record, True) != replay.deck(record)
