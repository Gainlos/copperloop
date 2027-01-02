"""Exercise the local survey API using an invented board and no cached projects."""

import json
from collections import Counter
from hashlib import sha256
from pathlib import Path

import pytest

from copperloop.studio import survey

# The first pad rotates from (2,1) to (1,-2). Its 90-degree pad angle is global.
BOARD = b"""(kicad_pcb
    (footprint "Demo" (layer "F.Cu") (at 10 10 90)
        (property "Reference" "X7" (at 0 1 0) (layer "F.SilkS") (effects (font (size 1 1))))
        (property "Hidden" "hidden-marker" (layer "F.SilkS") (hide yes))
        (fp_rect (start -3 -1) (end 3 1) (layer "F.CrtYd") (stroke (width 0.1)))
        (fp_circle (center 0 0) (end 0 2) (layer "F.SilkS") (stroke (width 0.2)))
        (fp_poly (pts (xy 1 1) (xy 1 2) (xy 2 2)) (layer "F.SilkS") (stroke (width 0.2)))
        (pad "1" smd rect (at 2 1 90) (size 1.2 2) (layers "F.Cu" "F.Mask") (net "/LED_PWM"))
        (pad "2" thru_hole circle (at -1 0) (size 1 1) (drill 0.8) (layers "*.Cu") (net "GND"))
        (pad "" np_thru_hole circle (at -4 0) (size 2 2) (drill 2) (layers "*.Cu"))
        (pad "" smd rect (at 1 1) (size 1 2) (layers "F.Mask")))
    (via (at 6 11) (size 0.8) (drill 0.4) (layers "F.Cu" "B.Cu") (net "GND"))
    (segment (start 11 8) (end 15 8) (width 0.25) (layer "F.Cu") (net "/LED_PWM"))
    (segment (start 15 8) (end 15 5) (width 0.25) (layer "F.Cu") (net "/LED_PWM"))
    (segment (start 6 11) (end 10 11) (width 0.25) (layer "B.Cu") (net "GND"))
    (segment (start 0 15) (end 20 15) (width 0.4) (layer "F.Cu") (net "OTHER"))
    (gr_line (start 0 0) (end 20 0) (layer "Edge.Cuts"))
    (gr_line (start 20 0) (end 20 20) (layer "Edge.Cuts"))
    (gr_line (start 20 20) (end 0 20) (layer "Edge.Cuts"))
    (gr_line (start 0 20) (end 0 0) (layer "Edge.Cuts"))
    (gr_text "private-marker" (at 10 16) (layer "B.SilkS") (effects (font (size 1 1))))
    (zone (net "GND") (layer "F.Cu")
        (polygon (pts (xy 1 1) (xy 19 1) (xy 19 19) (xy 1 19)))
        (filled_polygon (layer "F.Cu") (pts (xy 1 1) (xy 4 1) (xy 4 4) (xy 1 4))))
    (zone (layer "B.Cu") (keepout (tracks not_allowed) (vias not_allowed) (pads allowed))
        (polygon (pts (xy 2 2) (xy 5 2) (xy 5 5) (xy 2 5))))
)"""


@pytest.fixture
def pcb(monkeypatch):
    monkeypatch.setattr(survey, "BOARD_SHA256", sha256(BOARD).hexdigest())
    return BOARD


def test_only_exact_pristine_bytes_are_admitted():
    for source in (BOARD, b"\xff", b"a" * 600_000, bytearray(BOARD), "x", Path("x")):
        with pytest.raises(ValueError, match="unexpected_survey_source"):
            survey.anchors(source)


def test_anchors_deduplicate_track_ends_and_preserve_pin_and_layer_identity(pcb):
    data = survey.anchors(pcb)
    assert data["board_sha256"] == sha256(pcb).hexdigest()
    assert data["board_bounds_mm"] == [0, 0, 20, 20] and data["units"] == "mm"
    assert data["drc_checked"] is False
    assert data["total"] == len(data["items"]) == 5
    assert {point["net"] for point in data["items"]} == {"/LED_PWM", "GND"}
    pins = {i["pad"]: i for i in data["items"] if i["kind"] == "pad"}
    assert pins["1"] == dict(
        kind="pad", ref="X7", pad="1", xy_mm=[11, 8], layers=["F.Cu"], net="/LED_PWM"
    )
    assert pins["2"]["layers"] == ["F.Cu", "B.Cu"]
    assert pins["2"]["xy_mm"] == [10, 11]
    assert [i["xy_mm"] for i in data["items"] if i["kind"] == "endpoint"] == [[15, 5], [15, 8]]
    assert [i["xy_mm"] for i in data["items"] if i["kind"] == "via"] == [[6, 11]]
    assert data == json.loads(json.dumps(data, allow_nan=False))
    data["items"][0]["xy_mm"][0] = -1
    assert survey.anchors(pcb)["items"][0]["xy_mm"] == [11, 8]
    with pytest.raises(ValueError, match="unexpected_survey_source"):
        survey.window(pcb + b"\n", 10, 10, 1)


def test_conservative_pad_courtyard_and_silk_transforms(pcb):
    data = survey.window(pcb, 10, 10, 11)
    items = data["items"]
    assert Counter(i["kind"] for i in items) == {
        "pad": 2,
        "hole": 1,
        "aperture": 1,
        "silk": 2,
        "silk_text": 2,
        "courtyard": 1,
        "track": 4,
        "via": 1,
        "edge": 4,
        "zone_outline": 1,
        "keepout": 1,
    }
    pad = next(i for i in items if i.get("pad") == "1")
    assert pad["bounds_mm"] == [10, 7.4, 12, 8.6]
    assert next(i for i in items if i["kind"] == "courtyard")["bounds_mm"] == [
        8.95,
        6.95,
        11.05,
        13.05,
    ]
    assert [i["bounds_mm"] for i in items if i["kind"] == "silk"] == [
        [7.9, 7.9, 12.1, 12.1],
        [10.9, 7.9, 12.1, 9.1],
    ]
    assert next(i for i in items if i["kind"] == "hole")["drill_mm"] == 2
    encoded = json.dumps(data, allow_nan=False)
    assert json.loads(encoded) == data
    assert "marker" not in encoded and "uuid" not in encoded and "solution" not in encoded


def test_closed_window_detects_crossings_boundaries_keepouts_and_local_fill(pcb):
    # Neither endpoint lies in this window. The copper edge just touches it.
    hit = survey.window(pcb, 6, 15.3, 0.1)
    assert any(i["kind"] == "track" and i["net"] == "OTHER" for i in hit["items"])
    assert not any(i["kind"] == "track" for i in survey.window(pcb, 6, 15.31, 0.1)["items"])
    assert len([i for i in survey.window(pcb, 0, 0, 0.1)["items"] if i["kind"] == "edge"]) == 2
    inside = survey.window(pcb, 3, 3, 0.1)["items"]
    assert next(i for i in inside if i["kind"] == "keepout")["prohibited"] == ["tracks", "vias"]
    assert next(i for i in inside if i["kind"] == "zone_outline")["source_fill_at_center"]
    assert not next(i for i in hit["items"] if i["kind"] == "zone_outline")["source_fill_at_center"]


def test_paging_is_stable_and_results_cannot_mutate_cached_objects(pcb):
    full = survey.window(pcb, 10, 10, 15, limit=64)
    offset, rows = 0, []
    while offset is not None:
        page = survey.window(pcb, 10, 10, 15, offset=offset, limit=3)
        assert page["total"] == full["total"] and page["offset"] == offset
        assert 0 < len(page["items"]) <= 3
        rows.extend(page["items"])
        offset = page["next_offset"]
    assert rows == full["items"]
    full["items"][0]["layers"].clear()
    full["board_bounds_mm"][0] = 100
    again = survey.window(pcb, 10, 10, 15)
    assert again["items"] == rows and again["board_bounds_mm"] == [0, 0, 20, 20]
    beyond = survey.window(pcb, 10, 10, 15, offset=4096)
    assert beyond["items"] == [] and beyond["next_offset"] is None


@pytest.mark.parametrize(
    "fields",
    [
        dict(radius=0),
        dict(radius=-1),
        dict(radius=15.00001),
        dict(radius=True),
        dict(radius=float("nan")),
        dict(x=-1),
        dict(y=21),
        dict(x=float("inf")),
        dict(y=float("nan")),
        dict(x="10"),
        dict(limit=True),
        dict(limit=65),
        dict(limit=0),
        dict(offset=-1),
        dict(offset=4097),
        dict(offset=1.2),
    ],
)
def test_window_rejects_unbounded_or_malformed_inputs(pcb, fields):
    args = dict(x=10, y=10, radius=2)
    with pytest.raises(ValueError, match="invalid_survey"):
        survey.window(pcb, **(args | fields))
