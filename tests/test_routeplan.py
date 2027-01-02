import shutil
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.routeplan import client, confirm, study
from copperloop.routeplan import runner as r

ROOT = Path("docs/evaluation/v111")


@pytest.fixture(scope="module")
def artifact():
    return r.load(ROOT)


def test_geometry_prices(artifact):
    meta, proof, measured = artifact
    stats = meta["results"]["stats"]
    assert stats["minimal"]["mean_mm"] == 22.337728
    assert stats["length"]["mean_mm"] == 19.923569
    assert stats["length"]["mean_vias"] > stats["holes"]["mean_vias"]
    assert stats["length"]["below"] > stats["headroom"]["below"]
    assert stats["headroom"]["reachable_but_below"] == 1
    assert proof["misses"] == [629]
    assert len(measured["changes"]) == 12
    assert r.check(ROOT)["choices"] == 15


@pytest.mark.parametrize("i", [296, 34794, 15965, 629])
def test_inspect(artifact, i):
    meta, proof, measured = artifact
    prices = study.costmap(measured)
    for arm in client.ARMS:
        label = f"{i}/{arm}"
        direct = confirm.trace(i, arm, prices)
        assert direct == proof["recorded"][label]
        if i == 629:
            assert label not in meta["observed"]
            continue
        choice = direct["answer"]
        check = meta["observed"][label]
        assert (check["mm"], check["vias"]) == prices[tuple(choice["topology"])]
        assert check["qualified"] and check["minimum"] >= 0


@pytest.mark.parametrize("arm", client.ARMS)
def test_no_unauthorized_stock(artifact, arm):
    prices = study.costmap(artifact[2])
    order = study.inv.spec(296)
    ranked = client.choices(order, arm, prices)
    assert len(set(ranked)) == 324
    for top, d in ranked:
        assert all(v in options for v, options in zip(d, order["stock"], strict=True))
        assert top in prices


@pytest.mark.parametrize(
    "flaw",
    [
        "board",
        "footprint",
        "pinout",
        "design",
        "report",
        "refill",
        "missing",
        "selection",
        "witness",
    ],
)
def test_binding(artifact, flaw):
    meta, proof, measured = artifact
    claims = deepcopy(meta["receipts"])
    key = "296/length"
    sample = claims["projects"][claims["links"][key]]
    if flaw == "board":
        sample["check"]["files"]["board.kicad_pcb"] = "other"
    if flaw == "footprint":
        sample["geometry"] = "other"
    if flaw == "pinout":
        sample["check"]["pinout"] = "other"
    if flaw == "design":
        sample["check"]["design"][0] = 1600
    if flaw == "report":
        sample["reports"][1]["opens"] = 1
    if flaw == "refill":
        sample["reports"][1]["refilled"] = False
    if flaw == "missing":
        del claims["links"][key]
    if flaw == "selection":
        claims["links"][key] = claims["links"]["296/holes"]
    if flaw == "witness":
        sample["check"]["points"][0] += 1
    with pytest.raises(ValueError):
        confirm.native(meta["results"], proof, claims, measured)


def test_no_unmeasured_submission(artifact):
    prices = study.costmap(artifact[2])
    spec = study.inv.spec(296)
    spec["budget"] = 8
    assert client.execute(spec, "headroom", prices, lambda *args: [1] * 10) == {"review": True}
    with pytest.raises(ValueError):
        client.choices(spec, "fabricated", prices)


@pytest.mark.parametrize("name", ("PLAN.md", "study.json", "direct.json.gz", "protocol.json"))
def test_mutated_snapshot(tmp_path, name):
    for d in ("v110", "v111"):
        shutil.copytree(ROOT.parent / d, tmp_path / d)
    (tmp_path / "v111" / name).write_bytes(b"{}")
    with pytest.raises(ValueError):
        r.load(tmp_path / "v111")
