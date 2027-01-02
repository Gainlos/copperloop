from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.comparison.plan import read
from copperloop.expansion import sensitivity, study

BASE = Path(__file__).resolve().parents[1] / "docs/evaluation"


def test_every_gate_subset_is_accounted_for():
    data = read(BASE / "v32/sensitivity.json")
    rows = data["subsets"]
    assert len(rows) == 64 and [tuple(r["retain"]) for r in rows] == list(sensitivity.subsets())
    for first in rows:
        for second in rows:
            if set(first["retain"]).issubset(second["retain"]):
                assert first["false_accepts"] >= second["false_accepts"]
    assert sum(not r["false_accepts"] for r in rows) == data["matching"] == 8
    assert data["reference"]["matching_values"] == {"0": 20, "1": 6, "2": 1}


def test_sensitivity_requires_the_same_catalogue_and_coherent_statuses():
    rows = []
    from copperloop.expansion import spec

    for key, case in study.population().items():
        purchase = spec.purchase(spec.base()["bom"] | case["bom"])
        eligible = not purchase["shortage"] and purchase["within_budget"]
        flags = dict.fromkeys(sensitivity.GATES[:-1], True)
        flags["existing"] = key != "0001"
        rows.append(
            dict(
                id=key,
                tap=case["netlist"]["R3"][0],
                r=case["bom"]["R3"],
                c=case["bom"]["C3"],
                gates=flags,
                nominal=True,
                eligible=eligible,
                passed=eligible and all(flags.values()),
            )
        )
    d = sensitivity.evaluate(rows)
    assert d["omissions"]["existing"]["sole_failure"] == 1
    assert d["omissions"]["purchase"]["sole_failure"] == 48
    for k, v in (
        ("id", "0002"),
        ("passed", True),
        ("passed", None),
        ("eligible", False),
        ("gates", {}),
        ("r", "wrong"),
    ):
        bad = deepcopy(rows)
        bad[0][k] = v
        with pytest.raises(ValueError):
            sensitivity.evaluate(bad)
