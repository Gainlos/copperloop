import json
from pathlib import Path

from copperloop.eco.paired import bilateral, stress

DOC = Path(__file__).resolve().parents[1] / "docs/eco"


def test_distinct_movers_must_hit_fixed_neighbours_together():
    view = {"order": {"start": [["X"], ["Y"]]}}

    def failure(*pairs):
        return {}, {"stage": "placement", "problems": {"overlaps": pairs}}

    left = failure(["L", "X"], ["X", "R"])
    right = failure(["Y", "L"])
    assert bilateral.involved(view, [left, right]) == ["Y"]
    assert bilateral.involved(view, [right, left]) == ["X"]
    assert bilateral.involved(view, [failure(["Y", "X"])]) == []
    assert bilateral.involved(view, [failure(["X", "L"], ["L", "Y"])]) == ["X", "Y"]
    assert not bilateral.move(view, {}, [left, right])


def test_hold_the_starts_and_ungated_trajectories_fixed():
    data = json.loads((DOC / "bilateral/summary.json").read_bytes())
    old = json.loads((DOC / "translate/summary.json").read_bytes())
    assert data["design"] == stress.design(list(old["cases"]), stress.BILATERAL)
    groups = []
    for key, c in data["cases"].items():
        assert c["rows"][::2] == old["cases"][key]["rows"][1::2]
        checked = False
        for i, (a, b) in enumerate(zip(c["rows"][::2], c["rows"][1::2], strict=True), 1):
            g = stress.pair_stats(key, i, c["view"], [a, b])
            assert a["probes"] == b["probes"] and len(b["probes"]) == 1
            assert a["attempts"][0] == b["attempts"][0] and len(b["attempts"]) <= 4
            if g["translations"] and not checked:
                stress.validate(b, c["view"], b["probes"][0]["search"], "bilateral")
                checked = True
            for t in g["translations"]:
                motion = b["attempts"][t["submission"] - 1]["proposal"]
                if len(t["movers"]) == 2:
                    assert motion["a"] == motion["b"] == t["offset"]
            groups.append(g)
        assert checked
    stats = json.loads((DOC / "bilateral/statistics.json").read_bytes())
    assert stats["groups"] == groups and len(groups) == 76
    assert stress.summarize(groups, ("translate", "bilateral")) == stats["totals"]
