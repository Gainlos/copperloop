from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.velotrial import runner as v

ROOT = Path("docs/evaluation/v98")
P = v.core._read_record(ROOT / "protocol.json")


def trials():
    rows = {}
    for n, order in enumerate(P["arm_orders"], 1):
        for arm in order:
            score = {"noop": 0.0, "independent": 0.5, "reference": 1.0}[arm]
            row = dict(
                arm=arm, status="scored", elapsed_ms=1, reward=score, pair=[score, score], hints=[]
            )
            if arm == "independent":
                row["binding"] = P["delivery"]
            rows[f"{n}-{arm}"] = row
    return rows


def test_verified():
    p, doc, items = v.inputs(ROOT)
    assert p == P and len(items) == 60 and len(doc["negative"]["guard"]) == 11
    assert p["code"]["pcba_velo_trial.py"] == v.digest(Path("ci/pcba_velo_trial.py").read_bytes())
    observed, _, _, _ = v.load(ROOT)
    assert observed["model_runs"] == 0 and observed["independent_products"] == 1
    assert sum(observed[k] for k in ("labeled_runs", "timeouts", "unavailable")) == 6


def test_eligibility():
    rows = trials()
    assert v.summarize(P, rows)["replicated_score"] == 0.5
    rows["1-noop"].update(reward=0.2, pair=[0.2] * 2)
    result = v.summarize(P, rows)
    assert result["replicated_score"] is None and result["eligible"] == [0.5]


@pytest.mark.parametrize("reason", ("timeout", "unscored"))
def test_unavailable_is_distinct(reason):
    rows = trials()
    rows["1-independent"] = dict(
        arm="independent",
        elapsed_ms=45,
        phase="verifier",
        status=reason,
        reward=None,
        binding=P["delivery"],
    )
    r = v.summarize(P, rows)
    assert r["replicated_score"] is None and r["eligible"] == [0.5]
    rows["1-independent"]["reward"] = 0
    with pytest.raises(ValueError):
        v.summarize(P, rows)


@pytest.mark.parametrize(
    "patch",
    (
        {"arm": "noop"},
        {"elapsed_ms": -1},
        {"raw": "leak"},
        {"binding": "fake"},
        {"pair": [0, 0]},
        {"reward": 1},
        {"hints": ["novel"]},
    ),
)
def test_tampering(patch):
    rows = trials()
    rows["2-independent"].update(patch)
    with pytest.raises(ValueError):
        v.summarize(P, rows)


def test_count_order():
    wrong = deepcopy(P)
    wrong["arm_orders"][1].reverse()
    with pytest.raises(ValueError):
        v.summarize(wrong, trials())
    rows = trials()
    rows.pop("1-reference")
    with pytest.raises(ValueError):
        v.summarize(P, rows)
