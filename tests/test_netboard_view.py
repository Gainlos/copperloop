"""Synthetic display records. No native run, snapshot or private data required."""

import base64
import hashlib
import json
import re
from xml.etree import ElementTree

import pytest

from copperloop.netboard import view
from copperloop.netwindow import analytic, nodes


@pytest.fixture
def rows():
    examples = []
    for index, top in enumerate((*nodes.TOPOLOGIES, nodes.TOPOLOGIES[0]), 1):
        negative = index == 13
        examples.append(
            dict(
                key=f"N{index:02}",
                topology=list(top),
                design=[2230, 22000, 6040] if negative else [4930, 51000, 10700],
                margins=[
                    1.0,
                    2.0,
                    3.0,
                    4.0,
                    5.0,
                    6.0,
                    7.0,
                    -125.0 if negative else 125.0,
                    9.0,
                    10.0,
                ],
                feasible=index if not negative else 1,
                segments=30 + index,
                vias=3,
                mm=10.25,
                changed=[] if index in (1, 13) else ["V5", "LOW"],
                native=[
                    dict(version="test-a", errors=0, opens=0, warnings=0),
                    dict(version="test-b", errors=0, opens=0, warnings=2),
                ],
            )
        )
    return examples


def unpack(page):
    return json.loads(page.split("const data=", 1)[1].split(";\n", 1)[0])


@pytest.mark.parametrize("top", nodes.TOPOLOGIES)
def test_drawing_tracks_real_threshold_connections(top):
    design = [4930, 19100, 43200]
    row = {"topology": top, "design": design}
    root = ElementTree.fromstring(view._drawing(row))
    branches = {g.attrib["data-resistor"]: g for g in root.findall("g")}
    assert set(branches) == {"R4", "R5", "R6", "R7"}
    endpoints = {
        "R4": (top[0], "LOW"),
        "R5": ("LOW", "GND"),
        "R6": (top[2], "HIGH"),
        "R7": ("HIGH", top[1]),
    }
    for ref, pair in endpoints.items():
        symbol = branches[ref]
        assert (symbol.attrib["data-one"], symbol.attrib["data-two"]) == pair
        rect = symbol.find("rect")
        assert (int(rect.attrib["width"]) > int(rect.attrib["height"])) == (pair == ("HIGH", "LOW"))
    if top[0] == "HIGH" and top[1] == "LOW":
        # Parallel branches must connect below R6 and above R5, outside the bodies.
        upper = branches["R6"].find("rect")
        lower = branches["R5"].find("rect")
        r4, r7 = (int(branches[ref].find("rect").attrib["y"]) + 8 for ref in ("R4", "R7"))
        assert (
            int(upper.attrib["y"]) + int(upper.attrib["height"]) < r4 < r7 < int(lower.attrib["y"])
        )
    assert len(root.findall("circle")) == 2
    assert view._network(row)["R5"][-1] == view._network(row)["R7"][-1] == 6040


@pytest.mark.parametrize("r4,r6", [(6040, 82000), (43200, 19100), (82000, 6040)])
def test_nominal_voltages_match_independent_series_parallel_solution(r4, r6):
    for topology in nodes.TOPOLOGIES:
        row = dict(design=[6040, r4, r6], topology=topology)
        low, high = analytic._ladder(r4, 6040, r6, 6040, {"V5": 5, "V12": 12}, *topology)
        solved = view._nominal(view._network(row))
        assert solved == pytest.approx(dict(LOW=low, HIGH=high), abs=1e-11, rel=0)
        texts = [t.text for t in ElementTree.fromstring(view._drawing(row)).findall("text")]
        assert f"{low:.3f} V" in texts and f"{high:.3f} V" in texts


def test_counts_and_native_records_are_kept_separate(rows):
    html = view.content(rows)
    assert html == view.content(rows)
    data = unpack(html)
    assert data["pins"] == ["R4.1", "R7.2", "R6.1"]
    assert data["rows"] == rows
    assert 'lang="zh-CN"' in html
    assert "不重复计入接法统计" in html
    assert "没有独立产品盲测或实物验证" in html
    assert html.count('<template id="diagram-') == 13
    assert data["rows"][-1]["margins"][7] < 0
    assert data["rows"][-1]["native"][1]["warnings"] == 2
    assert data["rows"][-1]["native"][1]["errors"] == 0


def test_absent_reports_are_not_silently_replaced(rows):
    rows[4]["native"] = []
    rows[6]["native"][0]["opens"] = 1
    rows[7]["native"][1]["errors"] = 5
    payload = unpack(view.content(rows))
    assert payload["rows"] == rows


def test_no_network_dependency_and_inert_data(rows):
    text = "</script><img src=x onerror=bad()>&\u2028"
    rows[3]["changed"] = [text]
    rows[2]["native"][0]["version"] = text
    html = view.content(rows)
    assert unpack(html)["rows"] == rows
    assert "default-src 'none'" in html and "fetch(" not in html
    assert "<img" not in html and ".innerHTML" not in html
    for tag in ("script", "style"):
        (source,) = re.findall(f"<{tag}>(.+?)</{tag}>", html, flags=re.S)
        key = base64.b64encode(hashlib.sha256(source.encode()).digest()).decode()
        assert f"{tag}-src 'sha256-{key}'" in html


@pytest.mark.parametrize(
    ("key", "bad"),
    [
        ("design", [4930, 43000, 6040]),
        ("topology", ["GND", "LOW", "V5"]),
        ("topology", ["V5", "LOW", "V5"]),
        ("topology", ["</svg>", "LOW", "V5"]),
        ("key", "N92"),
        ("feasible", 513),
        ("margins", [0] * 9),
        ("margins", [float("nan")] * 10),
        ("segments", -1),
        ("mm", float("inf")),
    ],
)
def test_refuses_invalid_inputs(rows, key, bad):
    rows[1][key] = bad
    with pytest.raises(ValueError):
        view.content(rows)


def test_deduplicate_topology_and_versions(rows):
    rows[-1]["feasible"] += 1
    with pytest.raises(ValueError, match="duplicated topology"):
        view.content(rows)
    rows[-1]["feasible"] -= 1
    rows[1]["native"] *= 2
    with pytest.raises(ValueError, match="versions"):
        view.content(rows)
