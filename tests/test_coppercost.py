import shutil
from pathlib import Path

import pytest

from copperloop.coppercost import archive
from copperloop.coppercost import geometry as g
from copperloop.coppercost import runner as r

BASE = Path("docs/evaluation/v110")


def track(x, u, y=0, v=0, n="N", side="F.Cu", width=200000):
    return [n, side, width, x * 1000000, y * 1000000, u * 1000000, v * 1000000]


def item(*lines):
    return dict(tracks=list(lines), holes=[])


@pytest.mark.parametrize(
    "new",
    [
        [track(10, 0)],
        [track(0, 3), track(3, 10)],
        [track(0, 5), track(3, 10)],
        [track(0, 10), track(0, 10)],
    ],
)
def test_no_uuid_or_split_penalty(new):
    delta = g.compare(item(track(0, 10)), item(*new))["total"]
    assert delta == dict(kept=10, removed=0, added=0, via_removed=0, via_added=0, via_kept=0)


@pytest.mark.parametrize(
    "change", [dict(n="Q"), dict(side="B.Cu"), dict(width=300000), dict(y=-5, v=5)]
)
def test_centerline_intersection(change):
    delta = g.compare(item(track(0, 10)), item(track(0, 10, **change)))["total"]
    assert delta["kept"] == 0 and delta["removed"] == 10 and delta["added"] >= 10


def test_overlap():
    before = item(track(0, 3, 0, 4), track(3, 6, 4, 8))
    after = item(track(9, 3, 12, 4))
    delta = g.compare(before, after)["total"]
    assert delta["kept"] == delta["removed"] == delta["added"] == 5
    assert archive.independent(before, after)["N"] == pytest.approx((5, 5, 5))


def test_move_hole():
    old = {"tracks": [], "holes": [["P", 1, 2, "F.Cu", "B.Cu", 6, 3]]}
    new = {"tracks": [], "holes": [["P", 1, 3, "F.Cu", "B.Cu", 6, 3]]}
    row = g.compare(old, new)["total"]
    assert row["via_removed"] == row["via_added"] == 1 and not row["via_kept"]


@pytest.mark.parametrize(
    "row",
    [
        b"(zone)",
        b"(arc)",
        b'(segment (start 1 1)(end 1 1)(width 0.2)(layer "F.Cu")(net 1))',
        b'(via micro (at 0 0)(size .6)(drill .3)(layers "F.Cu" "B.Cu")(net 1))',
    ],
)
def test_unsupported(row):
    with pytest.raises(ValueError):
        g.parse(b'(kicad_pcb (net 1 "P")' + row + b")")


@pytest.mark.parametrize("v", [True, 1e-8, "1.2", float("inf")])
def test_units(v):
    with pytest.raises(ValueError):
        g.nm(v)


def test_real_receipts():
    data = r.check(BASE)
    assert (data["samples"], data["decisions"], data["unique_deliveries"]) == (26, 62, 12)
    rows = data["changes"]
    assert len(rows) == 12 and not rows[0]["mm"] and not rows[0]["vias"]
    assert rows[6]["mm"] > rows[4]["mm"] + rows[2]["mm"] + 66
    assert rows[1]["vias"] > rows[10]["vias"] and rows[8]["vias"] == 0
    assert rows[11]["mm"] == pytest.approx(238.267951)
    assert abs(rows[11]["change"]["total"]["removed"] - rows[11]["change"]["total"]["added"]) < 1.01


@pytest.mark.parametrize("file", ("PLAN.md", "routes.json.gz", "study.json"))
def test_tamper(tmp_path, file):
    dest = tmp_path / "v110"
    shutil.copytree(BASE, dest)
    (dest / file).write_bytes(b"{}")
    with pytest.raises(ValueError):
        r.load(dest)
