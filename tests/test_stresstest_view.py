import base64
import copy
import hashlib
import json
import re
from pathlib import Path

import pytest

from copperloop.stresstest import runner, view


@pytest.fixture(scope="module")
def example_data():
    record, blob = runner.load(Path("docs/evaluation/v99"))
    witnesses = [runner.inspect(blob, key) for key in ("L168", "B03.022", "B01.407", "B04.153")]
    return record["results"], witnesses


def unpack(html):
    return json.loads(html.split("const data=", 1)[1].split(";\n", 1)[0])


def test_distinguishes_escaped_designs_and_missed_requirements(example_data):
    rendered = view.content(*example_data)
    assert rendered == view.content(*example_data)
    data = unpack(rendered)
    hub, lever = (data["results"][key] for key in ("hub", "lever"))
    assert data["costs"] == [0, 4, 8, 12, 16]
    assert (hub["designs"], lever["designs"]) == (9336, 512)
    row = hub["arms"]["orthogonal"]["8"]
    assert (row["escaped"], row["missed"], row["released"]) == (0, 10, 144)
    assert hub["sampling"]["16"]["escaped"] == dict(min=0, max=16, mean=2.5312, median=0)
    assert lever["sampling"]["16"]["missed"]["max"] == 0
    assert "64 sampling orders" in rendered and "No model calls or hardware tests" in rendered
    assert "previously seen" in rendered and "cannot establish an optimal budget" in rendered
    assert 'id="escaped"' in rendered and 'id="missed"' in rendered


def test_replays_worst_endpoint_and_sample_history(example_data):
    data = unpack(view.content(*example_data))
    phases = {e["case"][1]: e for e in data["examples"]}
    assert set(phases) == {"L168", "B03.022", "B01.407", "B04.153"}
    ex = phases["B01.407"]
    (miss,) = [f for f in ex["failures"] if f["requirement"] == "ceiling"]
    assert miss["observed"] == dict(sample=None, orthogonal=None, adaptive=10)
    assert miss["nominal"] > 0 > miss["worst"]
    assert 0 in ex["trials"]["orthogonal"]["first"]
    at = ex["trials"]["adaptive"]["points"][9]
    (observed,) = [v for p, v in ex["readings"] if p == at]
    assert observed[ex["requirements"].index("ceiling")] < 0
    assert len(miss["signs"]) == len(ex["axes"]) == 9


def test_safe_self_contained_page(example_data):
    results, witnesses = copy.deepcopy(example_data)
    unsafe = "</script><img src=x onerror=bad()>&\u2028"
    witnesses[0]["case"][1] = unsafe
    html = view.content(results, witnesses)
    assert unpack(html)["examples"][0]["case"][1] == unsafe
    assert "<img" not in html and "fetch(" not in html and ".innerHTML" not in html
    assert "default-src 'none'" in html
    for tag in ("script", "style"):
        (text,) = re.findall(f"<{tag}>(.+?)</{tag}>", html, flags=re.S)
        fingerprint = base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{fingerprint}'" in html


@pytest.mark.parametrize(
    ("path", "message"),
    [
        (("hub", "arms", "adaptive", "12", "missed"), "requirement totals"),
        (("lever", "arms", "sample", "8", "released"), "design totals"),
        (("hub", "sampling", "16", "escaped", "max"), "order range"),
        (
            ("hub", "arms", "orthogonal", "8", "by_requirement", "recover", "missed"),
            "requirement totals",
        ),
    ],
)
def test_inconsistent_summary_is_rejected(example_data, path, message):
    results, witnesses = copy.deepcopy(example_data)
    target = results
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = -1
    with pytest.raises(ValueError, match=message):
        view.content(results, witnesses)


@pytest.mark.parametrize(
    "mutation", ("missing", "duplicate", "wrong_first", "wrong_endpoint", "missing_probe")
)
def test_reject_incomplete_or_stale_evidence(example_data, mutation):
    results, witnesses = copy.deepcopy(example_data)
    selected = witnesses[0]
    if mutation == "missing":
        witnesses.pop(0)
    elif mutation == "duplicate":
        witnesses.append(selected)
    elif mutation == "wrong_first":
        selected["failures"][0]["observed"]["adaptive"] = 0
    elif mutation == "wrong_endpoint":
        selected["failures"][0]["worst"] = 0
    else:
        selected["trials"]["sample"]["points"].pop()
    with pytest.raises(ValueError):
        view.content(results, witnesses)
