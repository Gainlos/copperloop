import pytest

from copperloop.eco.paired import consistency as c


def test_varying_one_answer_changes_two_within_order_pairs():
    d = c.discordance("xxx", "xyy")
    assert (d["within"], d["between"], d["paired"]) == (2, 6, 2)
    assert d["unstable"] and not d["always_opposed"]
    assert c.discordance("xxx", "yyy") == dict(
        within=0, between=9, paired=3, always_opposed=True, unstable=False
    )
    assert c.discordance("xyx", "xyx")["paired"] == 0
    assert c.discordance("xyx", "xyx")["between"] == 4
    with pytest.raises(ValueError, match="triples"):
        c.discordance("xy", "xyy")


def test_rounds_preserve_all_prompts_and_use_separate_orders():
    cards = {str(i): dict(moves=[[i, 1], [i, 2]]) for i in range(9)}
    original = [text for _, _, text in c.f.schedule(cards)]
    rounds = list(c.schedule(cards))
    assert len(rounds) == 36
    for repeat in (2, 3):
        rows = [(i, t) for r, i, t in rounds if r == repeat]
        assert sorted(rows) == list(enumerate(original))
        assert rows != list(enumerate(original))
    assert rounds[0][1] == 17 and rounds[18][1] == 1
