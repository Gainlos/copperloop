"""A one-sided fallback must earn the same budget as the frozen control."""

import json
from pathlib import Path

from copperloop.eco.paired import persistence, stress
from copperloop.eco.report import render

DOC = Path(__file__).resolve().parents[1] / "docs/eco/persistence"


def saved(name):
    return json.loads((DOC / f"{name}.json").read_bytes())


def test_contacts_require_two_distinct_offsets_on_the_same_stalled_mover():
    view = {"order": {"start": [["A"], ["B"]]}}

    def failure(offset=2, *, other="K", ref="B", kind="track", net="N", remaining=2):
        return (
            {"a": [0, 1], "b": [0, offset]},
            {
                "stage": "placement",
                "remaining": remaining,
                "problems": {"overlaps": [[other, "B"]], "pad_clearance": [[ref, kind, net]]},
            },
        )

    first = failure(1)
    assert not persistence.evidence(view, [first])
    assert persistence.evidence(view, [first, failure()]) == [["B", "K", "track", "N"]]
    for last in (
        failure(1),
        failure(other="J"),
        failure(other="A"),
        failure(ref="A"),
        failure(kind="via"),
        failure(net=""),
        failure(net="M"),
        failure(remaining=0),
    ):
        assert not persistence.evidence(view, [first, last])
    bilateral = failure()
    bilateral[1]["problems"]["overlaps"].append(["A", "X"])
    assert not persistence.evidence(view, [first, bilateral])
    route = ({}, {"stage": "routing"})
    assert not persistence.evidence(view, [first, route, failure()])


def test_all_paired_starts_preserve_the_control_and_attribute_each_recovery(tmp_path):
    data, plan, stats = saved("summary"), saved("plan"), saved("statistics")
    assert data["protocol"] == plan["protocol"] == stress.PERSISTENCE
    assert (
        data["design"] == plan["design"] == stress.design(list(data["cases"]), stress.PERSISTENCE)
    )
    previous = saved("../bilateral/summary")["cases"] | saved("../thermo/summary")["cases"]
    assert data["cases"].keys() == previous.keys()
    pairs = []
    for key, case in data["cases"].items():
        view, rows = case["view"], case["rows"]
        assert view == previous[key]["view"] and rows[::2] == previous[key]["rows"][1::2]
        schedules = stress.schedule(view, stress.PERSISTENCE)
        for i, (a, b, schedule) in enumerate(zip(rows[::2], rows[1::2], schedules, strict=True), 1):
            assert a["probes"] == b["probes"] and len(a["probes"]) == 1
            assert len(a["probes"][0]["sites"]) == 6 and len(b["attempts"]) <= 4
            if key == "E14" and i in (1, 13):
                stress.validate(b, view, schedule, "persistence")
            g = stress.pair_stats(key, i, view, [a, b])
            pairs.append(g)
            if key != "E14" or i == 13:
                assert not g["escapes"] and a["attempts"] == b["attempts"]
                continue
            assert a["attempts"][:2] == b["attempts"][:2] and g["diverged_at"] == 3
            assert not g["bilateral"]["passed"] and g["persistence"]["passed"]
            move = b["attempts"][2]["proposal"]
            assert move["a"] == move["b"]
            assert g["escapes"] == [
                {"submission": 3, "offset": move["a"], "contacts": [["R1", "U1", "track", "/SDA"]]}
            ]
    assert pairs == stats["groups"] and len(pairs) == 95
    assert stress.summarize(pairs, ("bilateral", "persistence")) == stats["totals"]
    assert stats["totals"]["gained"] == 18 and stats["totals"]["lost"] == 0
    render(tmp_path, dict(**data, stats=stats), stats, "stress.html")
    html = (tmp_path / "index.html").read_text()
    assert "V0.7.23" in html and "focusSites();" in html and "/*__FRAME__*/" not in html
