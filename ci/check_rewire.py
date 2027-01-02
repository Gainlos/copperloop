"""Bound, self-authored physical ECO and protected-file checks. No public task cache."""

import os
from pathlib import Path

import pytest
import sexpdata as sx

from copperloop.board import child, children
from copperloop.rewire import order, permit, witness
from copperloop.sheetdc import native

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def base():
    return native.files(ROOT / "docs/evaluation/v72", Path(os.environ["DOCK_PROJECT"]))


@pytest.mark.parametrize("key", list(order.ORDERS))
def test_witness(base, key):
    job = order.ORDERS[key]
    old = order.start(base, job)
    new = permit.build(old, job, *witness.intervention(key))
    record = permit.extract(old, new, job)
    result, card = native.run(new)
    assert record["action"] == "edit"
    assert not result["errors"] and not result["unconnected"] and not result["parity"]
    permit.protect(old, job, record, card)


def test_early_tap_passes_drc_but_is_out_of_scope(base):
    job = order.ORDERS["P04"]
    old = order.start(base, job)
    new = permit.build(old, job, "minus", witness.early())
    result, card = native.run(new)
    assert not result["errors"] and not result["unconnected"]
    with pytest.raises(ValueError, match="early_tap"):
        permit.protect(old, job, permit.extract(old, new, job), card)


@pytest.mark.parametrize(
    "tag",
    [
        "via",
        "pad",
        "track",
        "track_side",
        "duplicate",
        "width",
        "net",
        "layer",
        "id",
        "gap",
        "seg",
        "rotation",
        "fill",
    ],
)
def test_tamper(base, tag):
    job = order.ORDERS["P02"]
    old = order.start(base, job)
    raw = permit.build(old, job, "plus", witness.high())
    t = sx.loads(raw[native.NAME].decode())
    seg = children(t, "segment")
    fp = children(t, "footprint")[0]
    if tag == "via":
        t.remove(children(t, "via")[0])
    if tag == "pad":
        child(children(fp, "pad")[0], "at")[1] += 1
    if tag == "track":
        child(seg[0], "width")[1] += 0.01
    if tag == "track_side":
        child(seg[0], "layer")[1] = "B.Cu"
    if tag == "duplicate":
        t.append(seg[-1])
    if tag == "width":
        child(seg[-1], "width")[1] = 0.3
    if tag == "net":
        child(seg[-1], "net")[1] = 1
    if tag == "layer":
        child(seg[-1], "layer")[1] = "B.Cu"
    if tag == "id":
        child(seg[-1], "uuid")[1] = child(seg[0], "uuid")[1]
    if tag == "gap":
        child(seg[-1], "start")[1] += 0.002
    if tag == "seg":
        t.remove(seg[-1])
    if tag == "rotation":
        child(fp, "at").append(180)
    if tag == "fill":
        children(t, "zone")[0].append(sx.loads('(filled_polygon (layer "B.Cu"))'))
    raw[native.NAME] = sx.dumps(t).encode()
    with pytest.raises(ValueError):
        permit.extract(old, raw, job)


@pytest.mark.parametrize(
    "key",
    ["bom.csv", "sym-lib-table", "dock.kicad_sch", "Dock.kicad_sym", "dock.kicad_pro", "host.json"],
)
def test_preserve_others(base, key):
    job = order.ORDERS["P02"]
    old = order.start(base, job)
    with pytest.raises(ValueError, match="preserve_project"):
        permit.extract(old, old | {key: old[key] + b" "}, job)
