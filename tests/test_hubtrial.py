from copy import deepcopy
from pathlib import Path

import pytest
import sexpdata as sx

from copperloop.blind.workorder import digest
from copperloop.hubeco import layout
from copperloop.hubtrial import audit, runner, safeguard, view
from copperloop.revision import core

DIR = Path(__file__).resolve().parents[1] / "docs/evaluation/v82"


@pytest.fixture(scope="module")
def policy():
    return runner.inputs(DIR)[0]


def example(policy):
    rows = {}
    for i in (1, 2):
        for k, score in zip(audit.ARMS, (0.0, 0.5, 1.0), strict=True):
            row = dict(
                arm=k, status="scored", elapsed_ms=30, pair=[score, score], reward=score, hints=[]
            )
            if k == "independent":
                row.update(binding=policy["delivery"])
            rows[f"{i}-{k}"] = row
    return rows


def test_code(policy):
    for k, v in policy["code"].items():
        root = DIR.parents[2]
        if k == "safeguard.py":
            file = Path(safeguard.__file__)
        elif k == "contract.py":
            file = root / "src/copperloop/docking" / k
        else:
            file = root / "ci" / k
        assert digest(file.read_bytes()) == v
    assert policy["guard"]["pads"] == 50
    assert set(policy["guard"]["rejected"]) == {"renumber", "duplicate", "paste", "drill"}


def test_capture():
    policy, trials, summary, doc = runner.load(DIR)
    assert summary["independent_products"] == 1
    assert not summary["model_runs"] and not summary["production"]
    assert "dw-hub-v2.0-upgrade" in view.content(DIR, policy, trials, summary, doc)


def test_regimes(policy):
    trials = example(policy)
    assert audit.summarize(policy, trials)["repeated"]
    a = trials["2-reference"]
    a.update(pair=[0.0, 0.0], reward=0.0)
    sample = audit.summarize(policy, trials)
    assert not sample["repeated"] and not sample["batches"][1]["interpretable"]


@pytest.mark.parametrize(
    "field", ["pair", "reward", "hints", "elapsed_ms", "binding", "status", "arm"]
)
def test_forgery(policy, field):
    trials = example(policy)
    trials["1-independent"][field] = {
        "pair": [0.5, 0.8],
        "reward": False,
        "hints": ["bad"],
        "elapsed_ms": -1,
        "binding": "wrong",
        "status": "ignored",
        "arm": "reference",
    }[field]
    with pytest.raises(ValueError):
        audit.summarize(policy, trials)


@pytest.mark.parametrize("status", ["timeout", "unscored"])
def test_unavailable(policy, status):
    trials = example(policy)
    failure = trials["2-independent"]
    failure.update(status=status, reward=None, phase="verifier")
    failure.pop("pair")
    result = audit.summarize(policy, trials)
    assert result["labeled_runs"] == 5 and not result["repeated"]
    assert result["batches"][1]["rewards"]["independent"] is None
    assert result["timeouts"] + result["unavailable"] == 1
    failure.update(reward=0)
    with pytest.raises(ValueError):
        audit.summarize(policy, trials)


def test_missing(policy, tmp_path):
    trials = example(policy)
    for k, r in trials.items():
        core._write_record(tmp_path / (k + ".json"), r)
    assert runner.import_rows(tmp_path) == trials
    (tmp_path / "extra").touch()
    with pytest.raises(ValueError):
        runner.import_rows(tmp_path)
    trials.pop("1-noop")
    with pytest.raises(ValueError):
        audit.summarize(policy, trials)


def test_package():
    part = sx.loads(
        '(footprint "X" (at 1 2) (layer "F.Cu") (pad "1" smd rect (net 1 "A") (layers "F.Cu" "F.Paste") (at 0 1) (size 0.5 0.5)))'
    )
    changed = deepcopy(part)
    layout.get(changed, "at")[1] = 12
    layout.get(layout.get(changed, "pad"), "net")[1:] = [3, "Q"]
    assert safeguard.mechanical(part) == safeguard.mechanical(changed)
    layout.get(layout.get(changed, "pad"), "layers").pop()
    assert safeguard.mechanical(part) != safeguard.mechanical(changed)
