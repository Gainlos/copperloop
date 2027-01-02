import shutil
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.blind.workorder import digest
from copperloop.hub import exercise, runner, vectors

D = Path(__file__).resolve().parents[1] / "docs/evaluation/v80"


@pytest.fixture(scope="module")
def records():
    return runner.load(D)


def test_runs(records):
    summary = runner.summary(records)
    assert (summary["frames"], summary["scenarios"], summary["mutations"]) == (2884, 29, 10)
    assert not summary["failures"] and summary["prior"] == ["scanner-rearm"]
    assert all(summary["caught"].values())
    assert records["driver"] == digest((D.parents[2] / "ci/pcba_hub.py").read_bytes())


def test_old_drift(records):
    traces = [
        runner.inspect(records, k, "original", "scanner-rearm") for k in ("earlier", "current")
    ]
    assert [row[12]["faults"] for row in traces] == [["ready"], []]
    assert traces[1][13]["observed"]["ready"] == 2


def test_lock(tmp_path):
    shutil.copytree(D, tmp_path / "d")
    (tmp_path / "d/PLAN.md").write_text("change")
    with pytest.raises(ValueError):
        runner.load(tmp_path / "d")


@pytest.mark.parametrize(
    "key",
    [
        "frames",
        "failed",
        "output",
        "first",
        "arm_sha256",
        "differences",
        "wire",
        "arm_wire",
        "mutant",
        "missing",
    ],
)
def test_forgery(records, key):
    batch = deepcopy(records["current"]["batch"])
    results = batch["report"]["results"]
    row = results["original"]["offers"]
    if key == "mutant":
        results.pop("budget")
    elif key == "missing":
        results["original"].pop("scanner")
    elif key.endswith("wire"):
        row[key] = exercise.pack(b"A" * 40000)
    else:
        row[key] = "forged"
    with pytest.raises(ValueError):
        runner.audit(batch)


@pytest.mark.parametrize("key", list(exercise.MUTATIONS))
def test_controls(records, key):
    rows = records["current"]["batch"]["report"]["results"][key]
    assert any(r["failed"] > 0 for r in rows.values())
    with pytest.raises(ValueError):
        exercise.mutate(key, "")
    source = Path(exercise.__file__).with_name("hub.c").read_text()
    assert exercise.mutate(key, source) != source


def test_input_abi():
    assert vectors.INPUT.size == 96 and vectors.OUTPUT.size == 48
    s = vectors.Script()
    with pytest.raises(ValueError):
        s.frame(no_key=0)
    s.frame()
    assert {"nonce", "mask"} <= set(vectors.violations(s.steps[0][0], {}, bytes(48)))
    with pytest.raises(RuntimeError):
        exercise.assess(s, b"")
