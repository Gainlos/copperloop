import json
from pathlib import Path

from copperloop.eco.paired import stress, translate

DOC = Path(__file__).resolve().parents[1] / "docs/eco"


def archive(name="translate"):
    return json.loads((DOC / name / "summary.json").read_bytes())


def test_four_way_panel_retains_the_control_and_all_failures():
    data = archive()
    assert data["design"] == stress.design(["E10", "E11", "E12", "E13"], stress.TRANSLATE)
    prior = {**archive("coupling")["cases"], **archive("holdout")["cases"]}
    groups = []
    for key, c in data["cases"].items():
        assert c["rows"][::2] == prior[key]["rows"][1::2]
        checked = False
        for i, (a, b) in enumerate(zip(c["rows"][::2], c["rows"][1::2], strict=True), 1):
            assert a["probes"] == b["probes"] and len(b["probes"]) == 1
            assert a["attempts"][0] == b["attempts"][0] and len(b["attempts"]) <= 4
            g = stress.pair_stats(key, i, c["view"], [a, b])
            if g["diverged_at"] and not checked:
                stress.validate(b, c["view"], a["probes"][0]["search"], "translate")
                checked = True
            groups.append(g)
        assert checked
    stats = json.loads((DOC / "translate/statistics.json").read_bytes())
    assert groups == stats["groups"] and len(groups) == 76
    assert stress.summarize(groups, ("coupling", "translate")) == stats["totals"]
    assert (stats["totals"]["gained"], stats["totals"]["lost"]) == (19, 15)


def test_compact_requires_repeat_and_smaller_motion():
    c = archive()["cases"]["E13"]
    view, row = c["view"], c["rows"][1]
    batch = row["probes"][0]
    p, r = row["attempts"][0]["proposal"], row["replies"][0]
    move = translate.compact(view, batch, [(p, r)])
    assert move == row["attempts"][1]["proposal"] and move["a"] == move["b"]
    assert sum(x**2 for x in p["a"] + p["b"]) > 2 * sum(x**2 for x in move["a"])
    assert not translate.compact(view, batch, [(move, r)])
    assert not translate.compact(view, batch, [(p, dict(r, remaining=0))])
    assert not translate.compact(
        view, batch, [(p, dict(r, problems={"overlaps": [["R7", "NEW"]]}))]
    )
    assert translate.collisions(view, {"overlaps": [["R6", "R7"], ["U1", "R6"], ["U1", "U2"]]}) == {
        ("R6", "U1")
    }
