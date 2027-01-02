from copy import deepcopy
from itertools import product
from pathlib import Path

import numpy as np
import pytest

from copperloop.lampbench import deck, judge, observe, runner, stress

ROOT = Path("docs/evaluation/v93")


@pytest.fixture(scope="module")
def recorded():
    return runner.load(ROOT)[1]


def test_all_groups():
    report = runner.verify(ROOT)
    s = report["short"]
    assert s["cycles"] == 12553
    assert s["samples"] == 3098452
    g = s["groups"]
    assert g["isolated"]["failures"] == ["contact"]
    assert g["isolated"]["max_contact"] > 5
    assert "decode" in g["contact"]["failures"]
    assert g["joint"]["passed"] == g["nominal"]["passed"] == 6
    assert g["joint"]["slowest"] < 40
    assert g["joint"]["ripple"][0] > 78
    assert g["fixed"]["passed"] == 0
    assert g["refine"]["error"]["ma"] < 0.08
    assert report["lag"]["fixed_ideal"]["violating"] == 0
    assert report["lag"]["scaled_matched"]["violating"] > 0


@pytest.mark.parametrize(
    ("rail", "lamp", "scaled"), list(product((11.4, 12.0, 12.6), (6, 8), (True, False)))
)
def test_integral_forms(rail, lamp, scaled):
    current = np.array([0.048, 0.05, 0.055])
    y = stress.envelope(rail, lamp, 0.5, current, scaled, 0, 0)
    for x, a in zip(current, y, strict=True):
        assert a == pytest.approx(judge.periodic(rail, lamp, x * 12.5, 0.5, scaled)[0], abs=1e-9)


def test_invalid_dcm():
    assert np.isnan(stress.envelope(12.0, 6, 0.5, np.array([0.03]), False, 0, 0)[0])
    with pytest.raises(ValueError):
        judge.periodic(12.0, 8, 0.1)


def test_sequence(recorded):
    with pytest.raises(ValueError):
        judge.report(recorded[::-1])
    row = deepcopy(recorded[0])
    row["phases"][1]["cycles"][2][0] += 0.2
    with pytest.raises(ValueError):
        judge.analyze(row)
    row = deepcopy(recorded[0])
    del row["phases"][9]
    with pytest.raises(ValueError):
        judge.analyze(row)


def test_raw_clock():
    header = " ".join(deck.COLS) + "\n"
    line = "1e-6 1 2 3 4 5 6\n"
    with pytest.raises(ValueError):
        observe.trace((header + line * 1200).encode(), 50)
    with pytest.raises(ValueError):
        observe.trace((header + line.replace(" 1 ", " nan ") * 1200).encode(), 50)


def test_recovery_failure(recorded):
    row = deepcopy(recorded[0])
    for cycle in row["phases"][3]["cycles"]:
        cycle[2:] = [50.0, 10.0, 90.0]
    assert judge.analyze(row)["failures"] == ["brake"]


def test_tamper(tmp_path):
    for path in ("PLAN.md", "study.json", "cycles.json.gz"):
        (tmp_path / path).write_bytes((ROOT / path).read_bytes())
    with (tmp_path / "cycles.json.gz").open("ab") as f:
        f.write(b" ")
    with pytest.raises(ValueError, match="cycles"):
        runner.load(tmp_path)
