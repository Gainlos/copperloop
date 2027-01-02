import base64
import copy
import hashlib
import json
import re
from pathlib import Path

import pytest

from copperloop.fieldrepair import explain, runner, service, view


@pytest.fixture(scope="module")
def examples():
    spec, record, sessions = runner.load(Path("docs/evaluation/v102"))
    return explain.examples(spec, sessions, record["result"])


def payload(html):
    return json.loads(html.split("const data=", 1)[1].split(";\n", 1)[0])


def test_case_coverage_and_measured_flow(examples):
    html = view.content(examples)
    assert html == view.content(examples)
    data = payload(html)
    assert [r["key"] for r in data["cases"]] == list(service.KEYS)
    assert data["budget"] == 28
    assert data["methods"] == list(service.METHODS)
    assert all(set(case["methods"]) == set(service.METHODS) for case in data["cases"])
    assert "Local simulation" in html and "No model calls or hardware tests" in html
    assert "selected after the results" in html
    assert "KiCad 10 retains known mechanical issues" in html


def test_reuse_is_explicit_and_linked_to_the_earliest_failure(examples):
    records = payload(view.content(examples))["cases"]
    (selected,) = [c for c in records if c["key"] == "B05.512"]
    notes = selected["notes"]
    methods = selected["methods"]
    assert not any(n["source"] for n in notes["screen8"])
    assert [(i + 1, n["source"]) for i, n in enumerate(notes["reuse8"]) if n["source"]] == [
        (10, 4),
        (20, 4),
    ]
    first, second, last = [methods["reuse8"]["steps"][i - 1] for i in (4, 10, 20)]
    assert first["point"] == second["point"] == last["point"]
    assert first["parts"] != second["parts"] != last["parts"]
    assert first["failed"] == second["failed"] == [0] and not last["failed"]
    assert methods["screen8"]["steps"][11] == second and methods["screen8"]["steps"][23] == last
    assert len(methods["screen8"]["steps"]) == 28 and methods["screen8"]["output"] is None
    assert len(methods["reuse8"]["steps"]) == 27 and methods["reuse8"]["output"] == last["parts"]
    assert methods["nominal"]["status"] == "escape" and min(methods["nominal"]["final"]) < 0


def test_factory_limit_distinct_from_input_changes(examples):
    (selected,) = [c for c in examples if c["key"] == "B05.512"]
    output = selected["methods"]["reuse8"]["output"]
    assert sum(a != b for a, b in zip(output, selected["initial"], strict=True)) == 3
    assert sum(a != b for a, b in zip(output, view.PADS, strict=True)) == 2
    bad = copy.deepcopy(selected)
    bad["methods"]["reuse8"]["steps"][0]["parts"] = [590] * 6
    with pytest.raises(ValueError, match="dock authorization"):
        view._annotate(bad)


@pytest.mark.parametrize(
    ("mutation", "reason"),
    [
        ("wrong_observation", "negative margins"),
        ("wrong_schedule", "probe history"),
        ("wrong_parts", "probe history"),
        ("wrong_hash", "handoff"),
        ("premature", "handoff"),
        ("wrong_outcome", "outcome"),
        ("missing", "arm coverage"),
    ],
)
def test_binding_between_steps_and_delivery(examples, mutation, reason):
    (selected,) = [copy.deepcopy(c) for c in examples if c["key"] == "B05.512"]
    method = selected["methods"]["reuse8"]
    if mutation == "wrong_observation":
        method["steps"][9]["failed"] = []
    elif mutation == "wrong_schedule":
        method["steps"][9]["point"] = [1] * 9
    elif mutation == "wrong_parts":
        method["steps"][9]["parts"] = list(view.PADS)
    elif mutation == "wrong_hash":
        method["hash"] = "000"
    elif mutation == "premature":
        method["steps"].pop()
    elif mutation == "wrong_outcome":
        method["status"] = "escape"
    else:
        del selected["methods"]["nominal"]
    with pytest.raises(ValueError, match=reason):
        view._annotate(selected)


def test_witness_repetition_and_isolation(examples):
    rows = payload(view.content(examples))["cases"]
    lever = rows[0]["notes"]["reuse8"]
    assert [n["source"] for n in lever if n["source"]] == [10, 10, 10]
    assert all(not n["source"] for n in rows[2]["notes"]["reuse8"])
    for method in service.METHODS:
        assert rows[-2]["methods"][method]["status"] == "unresolved"
        assert rows[-1]["methods"][method]["status"] == "no_solution"
    with pytest.raises(ValueError, match="case selection"):
        view.content(examples[::-1])


def test_local_only_and_inert_labels(examples):
    cases = copy.deepcopy(examples)
    name = "</script><img src=x onerror=bad()>&\u2028"
    cases[0]["axes"][0] = name
    html = view.content(cases)
    assert payload(html)["cases"][0]["axes"][0] == name
    assert "default-src 'none'" in html
    assert "<img" not in html and "fetch(" not in html and ".innerHTML" not in html
    for tag in ("style", "script"):
        (text,) = re.findall(f"<{tag}>(.+?)</{tag}>", html, flags=re.S)
        hash_value = base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{hash_value}'" in html
