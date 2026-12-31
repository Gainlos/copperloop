import pytest

from copperloop.evaluation.pairs import summarize

REGIMES = ["legacy", "open", "mcp", "region"]
EDGES = [("legacy", "open"), ("open", "mcp"), ("mcp", "region")]
PLAN = dict(
    tasks={"H2": {}},
    controls=["naive"],
    arms=["agent"],
    regimes=REGIMES,
    k=3,
    models=[{"model": "x"}],
)


def row(model="x", arm="agent", regime="legacy", repeat=1, status="passed", map_chars=100):
    return dict(
        task="H2",
        model=model,
        arm=arm,
        regime=regime,
        repeat=repeat,
        status=status,
        map_chars=map_chars,
        input_tokens=10,
        output_tokens=5,
        elapsed_s=1.0,
        submissions=1,
    )


def scheduled():
    rows = [row("naive", "naive", r, map_chars=1) for r in REGIMES]
    chars = dict(legacy=10, open=20, mcp=20, region=50)
    for r in REGIMES:
        rows += [row(regime=r, repeat=i, map_chars=chars[r]) for i in range(1, 4)]
    return rows


def keyed(result):
    return {(p["task"], p["arm"], p["left"], p["right"]): p for p in result["pairs"]}


def test_overview_and_directed_pairs():
    rows = scheduled()
    for i, status in [
        (5, "runtime_error"),
        (9, "budget_exhausted"),
        (12, "runtime_error"),
        (15, "runtime_error"),
    ]:
        rows[i]["status"] = status
    result = summarize(PLAN, rows)
    overview = result["overview"]
    assert isinstance(overview, dict)
    for key in ("planned", "observed", "remaining", "passed", "runtime_errors", "budget_exhausted"):
        assert key in overview
    assert (overview["planned"], overview["observed"], overview["remaining"]) == (16, 16, 0)
    assert (overview["passed"], overview["runtime_errors"], overview["budget_exhausted"]) == (
        12,
        3,
        1,
    )
    pairs = keyed(result)
    assert {k for k in pairs if k[1] == "agent"} == {
        ("H2", "agent", left, right) for left, right in EDGES
    }
    assert {(p["left"], p["right"]) for p in result["pairs"]} == set(EDGES)
    assert all(p["model"] == "x" for p in result["pairs"] if p["arm"] == "agent")
    expected = {
        ("legacy", "open"): (True, 3, 1, 1, 1, 10),
        ("open", "mcp"): (True, 3, 0, 0, 3, 0),
        ("mcp", "region"): (True, 3, 0, 0, 3, 30),
    }
    for (left, right), (complete, matched, wins, losses, ties, chars) in expected.items():
        p = pairs[("H2", "agent", left, right)]
        assert p["complete"] is complete
        assert (p["matched"], p["wins"], p["losses"], p["ties"]) == (matched, wins, losses, ties)
        assert p["right_minus_left_chars"] == pytest.approx(chars)


def test_agent_unpaired_repeat_is_missing_not_a_win():
    rows = [
        r
        for r in scheduled()
        if not (r["arm"] == "agent" and r["regime"] == "legacy" and r["repeat"] == 3)
    ]
    result = summarize(PLAN, rows)
    assert (result["overview"]["observed"], result["overview"]["remaining"]) == (15, 1)
    p = keyed(result)[("H2", "agent", "legacy", "open")]
    assert p["complete"] is False
    assert (p["matched"], p["wins"], p["losses"], p["ties"]) == (2, 0, 0, 2)
    assert p["right_minus_left_chars"] == pytest.approx(10)


def test_no_matched_pair_has_null_char_delta():
    rows = [r for r in scheduled() if not (r["arm"] == "agent" and r["regime"] == "legacy")]
    result = summarize(PLAN, rows)
    assert result["overview"]["remaining"] == 3
    p = keyed(result)[("H2", "agent", "legacy", "open")]
    assert p["complete"] is False
    assert (p["matched"], p["wins"], p["losses"], p["ties"]) == (0, 0, 0, 0)
    assert p["right_minus_left_chars"] is None


def test_controls_k1_and_duplicates_rejected():
    rows = scheduled()
    result = summarize(PLAN, rows)
    overview = result["overview"]
    assert (overview["planned"], overview["observed"], overview["remaining"]) == (16, 16, 0)
    controls = [r for r in rows if r["arm"] == "naive"]
    assert len(controls) == 4 and all(r["repeat"] == 1 for r in controls)
    with pytest.raises(ValueError):
        summarize(PLAN, rows + [rows[4]])
