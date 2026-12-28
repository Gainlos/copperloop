"""Check the gate boundaries separately from its measured performance."""

import json
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.placement import selector

DOC = Path(__file__).resolve().parents[1] / "docs/confidence"
X = [0.0] * 8


def sample(gain, distance=0):
    return [[[[distance, *X[1:]], [1, 1, 1, 1 + gain]]]]


def assess(training):
    return selector.assess(training, X, selector.rank(training, X))


def test_exact_limits_and_equal_boards():
    training = {"a": sample(0.02, 0.5), "b": sample(0.02), "c": sample(0.02, 1)}
    result = assess(training)
    assert result["policy"] == result["proposed"] == "single"
    assert not result["fallback"]
    assert result["confidence"]["support"] == 2
    assert result["confidence"]["gain"] == 0.02
    training["b"] = sample(0.02, 0.500001)
    training["a"] *= 100
    result = assess(training)
    assert result["fallback"] and result["policy"] == "full"
    assert result["confidence"]["reasons"] == ["weak_support"]


def test_small_gain_or_unsupported_even_with_large_average():
    train = {str(i): sample(0.019999) for i in range(3)}
    assert assess(train)["confidence"]["reasons"] == ["small_gain"]
    train = {"a": sample(0.2), "b": sample(0), "c": sample(-0.01)}
    d = assess(train)
    assert d["confidence"]["gain"] > 0.02
    assert d["confidence"]["support"] == 1 and d["fallback"]
    train["a"] = sample(0.04)
    assert assess(train)["confidence"]["reasons"] == ["small_gain", "weak_support"]
    assert assess({"a": sample(0.5)})["fallback"]


def test_original_full_is_not_a_fallback_and_keeps_dynamic_widths(monkeypatch):
    monkeypatch.setattr(selector, "failures", lambda *args: [])
    train = {"a": sample(0), "b": sample(0)}
    view = dict(trade=dict(profile="compact"), moving={}, links=[])
    decision = selector.decide(train, view, [dict(score=71)], guard=True)
    assert not decision["fallback"] and decision["confidence"]["reasons"] == []
    assert decision["policy"] == decision["proposed"] == "full"
    assert decision["widths"] == [36, 12]


def test_recompute_on_next_retry(monkeypatch):
    monkeypatch.setattr(selector, "failures", lambda *args: [{"kind": "verification"}])
    monkeypatch.setattr(selector, "diagnose", lambda *args: {"widths": [28, 20]})
    view = dict(trade=dict(profile="separate"), moving={}, links=[])
    train = {str(i): sample(0.03) for i in range(3)}
    history = [dict(score=60)]
    decision = selector.decide(train, view, history, guard=True)
    assert decision["fallback"] and decision["widths"] == [28, 20]
    history.append(dict(score=0))
    decision = selector.decide(train, view, history, guard=True)
    assert decision["policy"] == "single" and decision["widths"] == [48]
    assert not decision["fallback"]


@pytest.mark.parametrize("flags", [["--recover"], ["--select"], ["--plan", "missing"]])
def test_exclusive_modes(flags, capsys):
    assert main(["place", "solve", "missing", "--guard", *flags]) != 0
    expected = "fixed plan" if "--plan" in flags else "Choose only one"
    assert expected in capsys.readouterr().err


def read(name):
    return json.loads((DOC / name).read_bytes())


def test_rebuild_including_controls(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(DOC))
    import guard_study

    data = read("summary.json")
    guard_study.report(tmp_path, data, guard_study.inputs())
    stats = json.loads((tmp_path / "statistics.json").read_bytes())
    assert stats == read("statistics.json")
    assert len(data["rows"]) == 88
    for r in data["rows"]:
        for a in r["attempts"]:
            c = a["confidence"]
            assert len(c["boards"]) == 3 and r["board"] not in c["boards"]
            assert a["fallback"] == (a["policy"] != a["proposed"])
            assert sum(a["widths"]) == 48
    start = stats["groups"]["start"]
    assert start["modes"]["guarded"]["passed"] == 29
    assert (start["modes"]["adaptive"]["gains"], start["modes"]["adaptive"]["losses"]) == (3, 0)
    assert start["accepted"] + start["fallbacks"] + start["baseline"] == start["retries"]
    assert start["first_decision"]["rejected"]["losses"] == 3
    for v in stats["controls"].values():
        assert v["n"] == 31
    html = (tmp_path / "index.html").read_text()
    payload = json.loads(
        html.split('id="report-data" type="application/json">')[1].split("</script>")[0]
    )
    assert payload["statistics"] == stats and payload["rows"] == data["rows"]


@pytest.mark.parametrize(
    "field",
    [
        "support",
        "distance",
        "reason",
        "policy",
        "fallback",
        "widths",
        "adaptive",
        "guarded",
        "control",
    ],
)
def test_reject_corruption(monkeypatch, field):
    monkeypatch.syspath_prepend(str(DOC))
    import guard_study
    from guard_audit import analyze

    data = read("summary.json")
    controls = read("controls.json")["controls"]
    row = data["rows"][0]
    step = row["attempts"][0]
    c = step["confidence"]
    if field == "support":
        c["support"] += 1
    elif field == "distance":
        next(iter(c["boards"].values()))["distance"] += 0.1
    elif field == "reason":
        c["reasons"] = []
    elif field == "policy":
        step["policy"] = step["proposed"]
    elif field == "fallback":
        step["fallback"] = False
    elif field == "widths":
        step["widths"] = [24, 24]
    elif field == "control":
        controls["weak_support"] = controls["small_gain"]
    else:
        row["scores"][field] += 1
    with pytest.raises(ValueError):
        analyze(data, *guard_study.inputs(), controls)
