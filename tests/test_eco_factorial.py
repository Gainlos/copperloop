import json

import pytest

from copperloop.eco.paired import factorial as trial
from copperloop.eco.report import render


@pytest.mark.parametrize(
    ("labels", "kind", "relabel", "reorder"),
    [
        ("XYXY", "strategy", 0, 0),
        ("YYYY", "label", 2, 0),
        ("YYXX", "position", 0, 2),
        ("YYXY", "mixed", 1, 1),
    ],
)
def test_orthogonal_changes_and_choice_decoding(labels, kind, relabel, reorder):
    outcome = trial.classify(labels)
    assert (outcome["kind"], outcome["relabel"], outcome["reorder"]) == (kind, relabel, reorder)


def test_serialised_text_really_starts_with_y():
    facts = {"moves": [{"a": [1, 2]}, {"a": [3, 4]}], "slots": [1, 2, 3, 4]}
    text = trial.f.prompt(facts, 0)
    reverse = trial.reversed_keys(text)
    assert json.loads(reverse) == json.loads(text)
    assert list(json.loads(reverse)) == ["Y", "X", "slots"]
    assert trial.f.digest(reverse) != trial.f.digest(text)


@pytest.mark.parametrize("name", ["consistency", "factorial"])
def test_widget_styles_are_included_on_disk(tmp_path, name):
    render(tmp_path, {}, {}, name + ".html")
    text = (tmp_path / "index.html").read_text(encoding="utf-8")
    assert "__CHOICES_CSS__" not in text and "max-width: 1140px" in text
