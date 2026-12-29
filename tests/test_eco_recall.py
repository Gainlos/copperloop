import json
from pathlib import Path

from copperloop.eco.paired import recall, stress

DOC = Path(__file__).resolve().parents[1] / "docs/eco"


def archive(name="recall"):
    return json.loads((DOC / name / "summary.json").read_bytes())


def test_recall_is_paired_with_all_previous_starts():
    data = archive()
    assert data["design"] == stress.design(["E10", "E11", "E12"], stress.RECALL)
    old = archive("safeguard")
    groups = []
    for k, c in data["cases"].items():
        assert c["rows"][::2] == old["cases"][k]["rows"][1::2]
        for i, (a, b) in enumerate(zip(c["rows"][::2], c["rows"][1::2], strict=True), 1):
            assert b["arm"] == "recall"
            assert a["probes"] == b["probes"] and len(a["probes"]) == 1
            assert a["attempts"][0] == b["attempts"][0] and len(b["attempts"]) <= 4
            if a["attempts"] != b["attempts"]:
                stress.validate(b, c["view"], a["probes"][0]["search"], "recall")
            groups.append(stress.pair_stats(k, i, c["view"], [a, b]))
    stats = json.loads((DOC / "recall/statistics.json").read_bytes())
    assert groups == stats["groups"] and len(groups) == 57
    assert stress.summarize(groups, ("safeguard", "recall")) == stats["totals"]


def test_identical_lengths_trigger_a_distant_offset_preserving_longer_channel():
    c = archive()["cases"]["E10"]
    r = c["rows"][9]
    history = [(t["proposal"], reply) for t, reply in zip(r["attempts"], r["replies"], strict=True)]
    assert not recall.stalled(history[:1])
    assert recall.stalled(history[:2])
    anchor, _ = history[0]
    chosen, reply = history[2]
    assert chosen["b"] == anchor["b"] and chosen["order"] == anchor["order"]
    assert reply["passed"] and reply["skew_mm"] < 1
    assert not recall.stalled(history)
    changed = dict(history[1][1], lengths_mm=[n + 1 for n in history[1][1]["lengths_mm"]])
    assert not recall.stalled([history[0], (history[1][0], changed)])


def test_priority_evidence_is_scoped_to_the_anchor():
    first = dict(a=[1, 0], b=[0, 1], order=[1, 2, 3, 4])
    anchor = dict(first, order=[2, 1, 3, 4])
    reply = dict(stage="routing", failed_net=2, blocking_indices=[1])
    h = [(first, reply)]
    assert recall.violates_priority(h, anchor, first)
    assert not recall.violates_priority(h, anchor, anchor)
    assert not recall.violates_priority(h, dict(anchor, a=[0, 1]), first)
    assert not recall.violates_priority([(first, dict(reply, blocking_indices=[]))], anchor, first)
