from pathlib import Path

import pytest

from copperloop.comparison.plan import read
from copperloop.suite import lineage

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation"


def inputs():
    return (
        read(ROOT / "v27/ledger/cards.json")["records"],
        lineage.sources(ROOT),
        read(ROOT / "v30/controls/summary.json")["trials"],
    )


def test_same_board_can_face_different_requirements_or_programs():
    result = lineage.link(*inputs())
    assert result == read(ROOT / "v31/lineage.json")
    assert (result["submissions"], result["matched"], result["direct"], result["distinct"]) == (
        57,
        55,
        44,
        31,
    )
    assert result["mixed_briefs"] == 3 and result["mixed_programs"] == 2
    assert result["missing"] == ["D01/unknown", "W01/joint-unsupported"]
    assert result["splits"]["valid"] == 0
    assert result["without_starters"]["valid"] == 14
    assert result["splits"]["possible"] == 126
    pair = next(f for f in result["files"] if any(r["id"] == "D04/joint" for r in f["members"]))
    assert (
        pair["mixed"]
        and pair["cam"]
        and {r["id"]: r["passed"] for r in pair["members"]}
        == {"D04/joint": True, "D05/prior_joint": False}
    )


@pytest.mark.parametrize("kind", ["reassigned", "orphan", "duplicate", "not_measured", "cam"])
def test_incomplete_or_inconsistent_group_is_rejected(kind):
    cards, obs, drawings = inputs()
    if kind == "reassigned":
        obs[0]["saved"] = obs[1]["saved"]
    elif kind == "orphan":
        obs[-1]["saved"] = "b" * 64
    elif kind == "duplicate":
        drawings.append(drawings[0])
    elif kind == "not_measured":
        obs[-1]["saved"] = None
    elif kind == "cam":
        drawings[0]["passed"] = True
    with pytest.raises(ValueError):
        lineage.link(cards, obs, drawings)


def test_control_families_remain_together_transitively():
    def row(task):
        return dict(task=task, arm="joint")

    groups = {"1": [row("A"), row("B")], "2": [row("B"), row("C")], "3": [row("D")]}
    result = lineage.partitions(groups, exclude_starters=False)
    assert result == dict(components=[["A", "B", "C"], ["D"]], valid=2, possible=14)
