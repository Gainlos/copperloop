"""Offline checks on new synthetic designs only."""

from copy import deepcopy
from xml.etree import ElementTree as ET

import pytest

from copperloop.multiplex import limits, nodal
from copperloop.multiplex.visual import bands, board, circuit

NS = "{http://www.w3.org/2000/svg}"
SERIES = ["isolated", 100, 220, 10, 150]
SHUNT = ["shunt", 100, 220, 1000, 150]
REVERSED = ["shunt", 2200, 10, 100, 470]
ATTACK = '"><script>alert(1)</script><a href="https://invalid/"'


def parse(text):
    root = ET.fromstring(text)
    assert root.tag == NS + "svg"
    assert root.get("role") == "img" and root.get("width") == "100%"
    assert root.findtext(NS + "desc") and root.findtext(NS + "title")
    assert root.get("viewBox") == "0 0 640 368"
    for part in root.iter():
        assert part.tag.removeprefix(NS) in {
            "svg",
            "title",
            "desc",
            "text",
            "line",
            "rect",
            "circle",
        }
        for key, value in part.attrib.items():
            assert key not in {"id", "href", "style", "class"} and not key.startswith("on")
            assert "url(" not in value
            if key in ("x", "x1", "x2", "cx"):
                assert 0 <= float(value) <= 640
            if key in ("y", "y1", "y2", "cy"):
                assert 0 <= float(value) <= 368
    return root


def labels(svg):
    return [v.text for v in svg.findall(NS + "text")]


def segments(svg, width=None):
    return [
        tuple(float(v.get(attr)) for attr in ("x1", "y1", "x2", "y2"))
        for v in svg.findall(NS + "line")
        if width is None or float(v.get("stroke-width")) == width
    ]


@pytest.mark.parametrize("design", [SERIES, SHUNT, REVERSED])
def test_electrical_paths(design):
    old = deepcopy(design)
    svg = parse(circuit(design))
    words = labels(svg)
    assert set(
        ("GPIO A", "GPIO B", "J1.1", "J1.3", "R1", "R2", "R3", "R4", "R5", "C1", "P", "TP1", "ADC")
    ) <= set(words)
    assert words.count("100 kΩ") >= 2
    for resistance in design[1:4]:
        assert f"{resistance} kΩ" in words
    assert f"{design[4]} pF" in words
    paths = segments(svg)
    for y in (102, 231):
        assert (145, y, 206, y) in paths and (266, y, 316, y) in paths
        assert (145, y, 316, y) not in paths
    assert (530, 166, 530, 222) in paths and (530, 234, 530, 295) in paths
    if design[0] == "isolated":
        assert "M" in words
        assert (316, 166, 376, 166) in paths and (436, 166, 587, 166) in paths
        assert (316, 166, 587, 166) not in paths
    else:
        assert "M" not in words
        assert (316, 166, 587, 166) in paths
        assert (410, 166, 410, 208) in paths and (410, 252, 410, 295) in paths
    assert old == design


@pytest.mark.parametrize("site", range(1, 11))
@pytest.mark.parametrize("design", [SERIES, SHUNT])
def test_fixture_projection(site, design):
    svg = parse(board(design, site))
    px = 111 + 2.5 * (site - 1)
    sensor = px + 6.5
    words = labels(svg)
    assert f"接触位  {site:02d}" in words
    assert any(f"{sensor:.1f}" in word and "109.0" in word for word in words)
    assert set(("J1", "R1", "R2", "R3", "R4", "R5", "C1", "TP1")) <= set(words)

    def xy(x, y):
        return round(27.5 + 13 * (x - 100), 5), round(51 + 13 * (y - 100), 5)

    assert len(segments(svg, 3.25)) == 5
    routes = segments(svg, 2.6)
    for h in (105, 113):
        assert (*xy(106, h), *xy(px - 0.825, h)) in routes
    if design[0] == "isolated":
        assert len(routes) == 7
        assert (*xy(px + 4.125, 109), *xy(sensor, 109)) in routes
        assert (*xy(sensor, 109), *xy(sensor, 105)) in routes
    else:
        assert len(routes) == 9
        assert (*xy(px + 0.825, 107), *xy(sensor, 107)) in routes
        assert (*xy(sensor, 107), *xy(sensor, 109)) in routes
    centres = [
        tuple(float(mark.get(k)) for k in ("cx", "cy", "r")) for mark in svg.findall(NS + "circle")
    ]
    assert (*xy(sensor, 109), 9.75) in centres
    assert (*xy(106, 105), 5.85) in centres
    assert (*xy(106, 109), 5.85) in centres
    assert (*xy(106, 113), 5.85) in centres


@pytest.mark.parametrize("case", limits.PROFILES)
@pytest.mark.parametrize("design", [SERIES, SHUNT, REVERSED, ["isolated", 100, 100, 33, 100]])
def test_levels_keep_ab_order_even_on_failure(case, design):
    data = nodal.measure(case, design)
    original = deepcopy(data)
    svg = parse(bands(data))
    assert data == original
    words = labels(svg)
    assert [w for w in words if w in limits.ORDER] == list(limits.ORDER)
    for lo, hi in data["bands"]:
        assert f"{lo:.4f} – {hi:.4f}" in words
    for value in data["thresholds"]:
        assert f"{value:.4f}" in words
    markers = segments(svg, 1.7)
    assert len(markers) == 3
    for i, cut in enumerate(data["thresholds"]):
        a, b, c, d = markers[i]
        assert a == c == round(81 + 364 * cut, 5)
        assert (b + d) / 2 == 129.5 + 45 * i
    status = "不足" if "gap" in data["failures"] else "达标"
    assert any(status in line and f"{data['metrics']['gap']:.4f}" in line for line in words)


def test_inline_repetition_and_no_untrusted_text():
    data = nodal.measure("balanced", SHUNT)
    data["witnesses"] = {"unexpected": ATTACK}
    rows = [circuit(SHUNT), board(SHUNT, 6), bands(data)]
    assert rows == [circuit(SHUNT), board(SHUNT, 6), bands(data)]
    fragment = "<main>" + "".join(rows * 2) + "</main>"
    assert "script" not in fragment and "https:" not in fragment
    assert len(ET.fromstring(fragment)) == 6
    for row in rows:
        parse(row)


@pytest.mark.parametrize("bad", [False, 0, 11, 1.0, ATTACK])
def test_unavailable_site(bad):
    with pytest.raises(ValueError):
        board(SERIES, bad)


@pytest.mark.parametrize("bad", [[ATTACK, *SHUNT[1:]], ["shunt", 100, 220, ATTACK, 220], None])
def test_invalid_input_design(bad):
    with pytest.raises(ValueError):
        board(bad, 1)
    with pytest.raises(ValueError):
        circuit(bad)


@pytest.mark.parametrize(
    "patch",
    [
        dict(bands=[]),
        dict(bands=[[0, 1]] * 3 + [[1, 0]]),
        dict(thresholds=[0.1, 0.2, ATTACK]),
        dict(thresholds=[float("nan"), 0.2, 0.3]),
        dict(thresholds=[0.01, 0.02, 0.03]),
        dict(metrics={"gap": ATTACK}),
        dict(metrics={"gap": float("inf")}),
        dict(failures=None),
        dict(bands=[[False, 0]] * 4),
    ],
)
def test_invalid_measurements(patch):
    with pytest.raises(ValueError):
        bands(nodal.measure("balanced", SERIES) | patch)
