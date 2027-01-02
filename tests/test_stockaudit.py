import copy
import shutil
from pathlib import Path

import pytest

from copperloop.stockaudit import catalog, compute, diagnosis, replay
from copperloop.stockaudit import runner as r

BASE = Path("docs/evaluation/v108")


@pytest.fixture(scope="module")
def bundle():
    return r.load(BASE)


def test_proof(bundle):
    meta, profiles, proof = bundle
    assert len(catalog.CHOICES) == 6144
    assert set(catalog.rank()) == set(range(6144))
    assert proof["count"] == 816 and proof["order_count"] == 408
    assert len(proof["replays"]) == 105 and sorted(proof["escape_designs"].values()) == [1, 10, 18]
    assert len(set(replay.additional()) | set(catalog.inv.selected())) == 320
    assert len(proof["cases"]["free8"]["escape"]) == 29
    assert len(proof["cases"]["free12"]["unresolved"]) == 76
    assert set(profiles) == set(catalog.ARMS)
    assert meta["risk"]["prefix"] == dict(
        high_counts=[4] * 7 + [0, 4], equal_axes=[[0, 8]], supplies={"-1/-1": 4, "-1/1": 4}
    )
    summary = r.check(BASE)
    assert summary["outcomes"]["free12"] == {
        "pass": 172391,
        "escape": 0,
        "unresolved": 76,
        "infeasible": 3149,
    }
    assert summary["outcomes"]["free8"] == {
        "pass": 172451,
        "escape": 29,
        "unresolved": 0,
        "infeasible": 3136,
    }


@pytest.mark.parametrize(
    "id0,bad,minimum", [(3147, 94, -39.901664), (3265, 128, -68.835432), (15685, 8, -2.328202)]
)
def test_error_examples(bundle, id0, bad, minimum):
    meta, _, proof = bundle
    case = next(v for v in meta["risk"]["results"]["free8"]["chosen"].values() if id0 in v["ids"])
    assert case["failures"][0]["min_value"] == minimum
    assert case["failures"][0]["corners"] == bad
    assert case["observed"]["free8"]["passed"] and not case["observed"]["free12"]["passed"]
    assert case["observed"]["free12"]["cost"] == 11
    answer = proof["replays"][f"{id0}/free8"]["answer"]
    assert answer["design"] == case["design"]


@pytest.mark.parametrize("idx", [0, 1022, 3147, 15685, 175615])
def test_global_and_local_order(idx):
    ids = list(replay.selection(idx, catalog.rank()))
    assert len(ids) == 324
    assert [catalog.CHOICES[i] for i in ids] == catalog.participant.plans(
        catalog.inv.spec(idx), "free8"
    )
    assert all(len(v) == 21**3 for v in compute.blocks().values())
    assert all(idx in compute.blocks()[catalog.CHOICES[i][1]] for i in ids[::25])


def test_bad_prefix(bundle):
    _, profiles, _ = bundle
    index = 3147
    key = next(replay.selection(index, catalog.rank()))
    modified = copy.copy(profiles["free8"])
    modified[key] = [1, True, "other"]
    with pytest.raises(ValueError, match="prefix"):
        replay.expand(index, "free8", [key, 9, 1, 1, 1], {"free8": modified})


@pytest.mark.parametrize("bad", ([], [[0]], [[1] * 9, [1] * 8]))
def test_incomplete_points(bad):
    with pytest.raises(ValueError):
        diagnosis.coverage(bad)


@pytest.mark.parametrize("name", ["PLAN.md", "study.json", "profiles.json.gz", "direct.json.gz"])
def test_mutated(tmp_path, name):
    path = tmp_path / "data"
    shutil.copytree(BASE, path)
    (path / name).write_bytes(b"{}")
    with pytest.raises(ValueError):
        r.load(path)
