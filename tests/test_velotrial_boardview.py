"""The board viewer must also work with a tiny, self-contained geometry fixture."""

import base64
import hashlib
import json
import re

import pytest

from copperloop.veloboard import shadow
from copperloop.velotrial import boardview


def sample(route):
    traces = "".join(
        f'(segment(start 1 {y})(end 8 {y})(layer "F.Cu")(width 0.2)(net {y}))' for y in (2, 3, 4)
    )
    planes = "".join(
        f'(zone(net 1)(net_name "GND")(layer "{s}.Cu")(filled_polygon(layer "{s}.Cu")'
        "(pts(xy 0 0)(xy 10 0)(xy 10 10)(xy 0 10))))"
        for s in ("F", "B")
    )
    return f"""(kicad_pcb(version 20241229)
        (net 1 "GND")(net 2 "SW")(net 3 "SWL")(net 4 "BST")(net 5 "CTRL")
        (gr_rect(start 0 0)(end 10 10))
        (footprint "Test:Instrument"(layer "F.Cu")(at 2 3)(property "Reference" "TP1")
            (pad "1" smd circle(at 0 0)(size 1 1)(net 3 "SWL")))
        (via(at {route} 1)(net 5)(size 0.6)(drill 0.3))
        (segment(start {route} 1)(end {route} 8)(layer "B.Cu")(width 0.2)(net 5))
        {traces}{planes})""".encode()


@pytest.fixture
def pair():
    raw = sample(5), sample(9)
    parts = {
        "TP1": dict(
            value="SWL",
            pins=["TP"],
            nets=["SWL"],
            mpn="DNP",
            manufacturer="None",
            footprint="Test:Instrument",
        )
    }
    metrics = {
        key: dict(segments=4, vias=1, mm=28, projection=shadow.inspect(board))
        for key, board in zip(("baseline", "guard"), raw, strict=True)
    }
    return *raw, parts, metrics


def test_both_versions_and_orientation(pair):
    result = boardview.content(*pair)
    assert result == boardview.content(*pair)
    data = json.loads(result.split("const model=", 1)[1].split(";\n", 1)[0])
    assert data["bounds"] == [0, 0, 10, 10]
    assert data["parts"]["TP1"]["pads"] == [[1, "SWL", 2, 3, 1, 1, 0.5, 0]]
    assert data["boards"]["baseline"]["metrics"]["projection"]["SWL"]["crossings"] == {
        "CTRL": [[5, 3]]
    }
    assert data["boards"]["guard"]["metrics"]["projection"]["SWL"]["crossings"] == {}
    assert data["boards"]["guard"]["tracks"][0] == ["CTRL", 1, 0.2, 9, 1, 9, 8]
    assert data["boards"]["baseline"]["vias"] == [["CTRL", 5, 1, 0.6, 0.3]]
    assert "<canvas " in result and 'data-layer="1"' in result


def test_escapes_untrusted_labels_and_seals_inline_code(pair):
    raw, guarded, items, metrics = pair
    payload = "</script><img src=x onerror=alert(1)>&\u2028"
    items["TP1"]["manufacturer"] = payload
    result = boardview.content(raw, guarded, items, metrics)
    assert "default-src 'none'" in result and "<img" not in result
    assert result.count("<script>") == result.count("</script>") == 1
    assert "fetch(" not in result and ".innerHTML" not in result
    for name in ("style", "script"):
        (code,) = re.findall(f"<{name}>(.*?)</{name}>", result, flags=re.S)
        receipt = base64.b64encode(hashlib.sha256(code.encode()).digest()).decode()
        assert f"{name}-src 'sha256-{receipt}'" in result
    data = json.loads(result.split("const model=", 1)[1].split(";\n", 1)[0])
    assert data["parts"]["TP1"]["manufacturer"] == payload


@pytest.mark.parametrize("field", ["projection", "segments", "mm", "vias"])
def test_refuses_stale_geometry(pair, field):
    pair[-1]["guard"][field] = 0
    with pytest.raises(ValueError, match="mismatch"):
        boardview.content(*pair)


@pytest.mark.parametrize(
    ("before", "after", "reason"),
    [
        (b"(at 2 3)", b"(at 2 4)", "inconsistent placements"),
        (b"(at 2 3)", b"(at 2 3 90)", "package position"),
        (b"(size 1 1)", b"(size 0 1)", "pad shape"),
        (b'(net 3 "SWL")))', b'(net 4 "BST")))', "pad mapping"),
        (b'"TP1"', b'"TP2"', "part population"),
    ],
)
def test_validates_pads_and_placement(pair, before, after, reason):
    left, right, items, metrics = pair
    with pytest.raises(ValueError, match=reason):
        boardview.content(left, right.replace(before, after), items, metrics)
