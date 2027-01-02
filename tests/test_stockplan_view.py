"""No execution logs or generated reports required."""

import base64
import hashlib
import json
import re

import pytest

from copperloop.netsearch import inventory as inv
from copperloop.stockplan import view
from copperloop.stresstest import participant


@pytest.fixture
def sample():
    stock = inv.decode(3147)
    design = [v[0] for v in stock]
    methods = {}
    summary = {}
    for name in view.ARMS:
        count = 12 if name == "free12" else 8
        failed = name == "free8"
        margins = [1.0] * 10
        if failed:
            margins[1] = -33.0
        steps = [[0] * 9, *participant.pairs(9)[:count]]
        events = [[list(inv.FITTED), list(design), list(p), [1.0] * 10] for p in steps]
        methods[name] = dict(
            status="escape" if failed else "pass",
            events=events,
            final=dict(topology=list(inv.FITTED), design=list(design), margins=margins),
        )
        outcomes = {
            "escape": int(failed),
            "pass": inv.SIZE - int(failed),
            "unresolved": 0,
            "infeasible": 0,
        }
        summary[name] = dict(
            count=inv.SIZE,
            outcomes=outcomes,
            calls=inv.SIZE * (count + 1),
            changed=40,
            extra_orders=2,
            extra_terminals=3,
            median_mv=4.5,
            min_mv=1.0,
        )
    return dict(
        summary=summary,
        examples=[dict(index=3147, stock=stock, solutions=[2, 8, 12, 12], arms=methods)],
    )


def unpack(html):
    return json.loads(html.split("const data=", 1)[1].split(";\n", 1)[0])


def test_census_and_observation_scope(sample):
    html = view.content(sample)
    assert html == view.content(sample)
    data = unpack(html)
    assert data["summary"] == sample["summary"]
    assert data["examples"] == sample["examples"]
    assert data["arms"] == list(view.ARMS)
    assert len(data["original"]) == 8 and {p[7] for p in data["original"]} == {-1}
    assert {p[8] for p in data["original"]} == {-1, 1}
    assert "未调用模型或测试硬件" in html and "工单相互关联" in html
    trial = data["examples"][0]["arms"]["free8"]
    assert trial["status"] == "escape"
    assert min(trial["final"]["margins"]) < 0
    assert min(min(e[-1]) for e in trial["events"]) >= 0


def test_inline_csp_and_escape(sample):
    bad = "</script><img src=x onerror=bad()>&\u2028"
    sample["summary"]["free8"]["digest"] = bad
    html = view.content(sample)
    assert unpack(html)["summary"]["free8"]["digest"] == bad
    assert "<img" not in html and "fetch(" not in html and ".innerHTML" not in html
    assert "default-src 'none'" in html
    for name in ("script", "style"):
        (source,) = re.findall(f"<{name}>(.*?)</{name}>", html, flags=re.S)
        code = base64.b64encode(hashlib.sha256(source.encode()).digest()).decode()
        assert f"{name}-src 'sha256-{code}'" in html


@pytest.mark.parametrize(
    ("field", "bad"),
    [
        ("count", 65536),
        ("extra_orders", 50),
        ("extra_terminals", 42),
        ("calls", 1),
        ("min_mv", 12.0),
    ],
)
def test_invalid_denominator_or_cost(sample, field, bad):
    sample["summary"]["balanced"][field] = bad
    with pytest.raises(ValueError):
        view.content(sample)


@pytest.mark.parametrize(
    "bad", ["order", "measure", "short", "status", "stock", "solution", "key", "margin", "final"]
)
def test_invalid_sequence_or_handoff(sample, bad):
    example = sample["examples"][0]
    trial = example["arms"]["free8"]
    if bad == "order":
        trial["events"][1][2][7] = 1
    elif bad == "measure":
        trial["events"][1][3][0] = -1
    elif bad == "short":
        trial["events"].pop()
    elif bad == "status":
        trial["status"] = "pass"
    elif bad == "stock":
        trial["events"][2][1][0] = 3
    elif bad == "solution":
        example["solutions"] = [1, 0, 1, 1]
    elif bad == "key":
        example["index"] = 3265
    elif bad == "margin":
        trial["final"]["margins"][1] = float("inf")
    else:
        trial["final"] = None
    with pytest.raises(ValueError):
        view.content(sample)
