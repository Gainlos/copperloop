import struct
from copy import deepcopy
from pathlib import Path

import pytest
import sexpdata as sx

from copperloop.blind.workorder import digest
from copperloop.hub import runner as previous
from copperloop.hubeco import layout, mapping, produce, runner, traces, verify, window

D = Path(__file__).resolve().parents[1] / "docs/evaluation/v81"


@pytest.fixture(scope="module")
def doc():
    return runner.load(D)


def test_evidence(doc):
    stats = runner.audit(D, doc)
    assert (stats["parts"], stats["pins"], stats["ki10_inherited"], stats["firmware_frames"]) == (
        83,
        270,
        8,
        2884,
    )
    assert not stats["production_approved"]
    assert doc["driver"] == digest((D.parents[2] / "ci/pcba_hub_eco.py").read_bytes())


@pytest.mark.parametrize(
    "field",
    [
        "opens",
        "errors",
        "parity",
        "connections",
        "gerbers",
        "pinout",
        "excellon",
        "refilled",
        "components",
        "version",
        "erc",
        "sensor",
        "frame",
    ],
)
def test_reject_changed_report(doc, field):
    record = deepcopy(doc["measured"])
    row = record["submitted"][1]
    if field == "sensor":
        record["controller"]["switches"]["01"] = [True, True, False]
    elif field == "frame":
        record["controller"]["results"].pop("host-latch")
    elif field == "erc":
        row[field]["error"] = {"fault": 1}
    elif field == "errors":
        row[field][0] = "unseen"
    else:
        row[field] = 0 if row[field] else 1
    prior = previous.load(D.parent / "v80")["current"]["batch"]["report"]["results"]["original"]
    with pytest.raises(ValueError):
        verify.reconcile(
            record["summary"], record["base"], record["submitted"], record["controller"], prior
        )


def test_volume():
    assert len(verify.NEW) == 19
    assert len(traces.LINKS) == 43
    assert len(layout.FILES) == 12
    assert len(layout.ADDITIONS) == len(verify.NEW)
    assert all(
        tuple(f"{ref}.{i}" for i in range(1, len(pins) + 1))
        == tuple(
            f"{ref}.{i}"
            for i, pin in enumerate(pins, 1)
            if f"{ref}.{i}" in verify.NETS[pin].split()
        )
        for ref, (_, _, pins) in layout.ADDITIONS.items()
    )


@pytest.mark.parametrize(("adc", "mask"), [(0, 64), (180, 96), (3000, 32)])
def test_convert(adc, mask):
    frame = bytearray(96)
    struct.pack_into("<H", frame, 28, adc)
    result = mapping.adapt(frame)
    assert result[50] == mask and not any(result[28:30])


def test_pin_mapping():
    frame = bytearray(48)
    frame[6] = frame[18] = 16
    result = mapping.normalized(frame)
    assert result[7] == result[19] == 32
    frame[18] = 0
    with pytest.raises(ValueError):
        mapping.normalized(frame)


def test_policy_drift():
    with pytest.raises(ValueError):
        produce.firmware({"hub.c": b""})


def test_limits():
    assert window.envelope()["limits"]["margin_mv"][0] > 10
    assert window.corner(window.OHMS, 4.75, 1.260, 1.223, 0.00025)["margin_mv"] < 0
    stress = (1000, *window.OHMS[1:])
    assert window.corner(stress, 5, 1.242, 1.242, 0)["decay_us"] is None


def maze():
    return sx.loads("""(kicad_pcb (gr_rect (start 0 0) (end 20 20))
      (footprint "A" (property "Reference" "X") (at 5 10) (layer "F.Cu")
       (pad "1" smd rect (at 0 0) (net 1 "G") (size 1 1)))
      (footprint "A" (property "Reference" "Y") (at 15 10) (layer "F.Cu")
       (pad "1" smd rect (at 0 0) (net 1 "G") (size 1 1)))
      (segment (start 10 0) (end 10 20) (layer "F.Cu") (net 2) (width 1)))""")


def test_route():
    board = maze()
    panel = traces.Panel(board)
    result = panel.join("X.1", "Y.1", 0.2)
    assert result[0] == (50, 100, 0) and result[-1] == (150, 100, 0)
    assert len(layout.children(board, "via")) == 2
    assert result == traces.Panel(maze()).join("X.1", "Y.1", 0.2)


def test_impossible():
    board = maze()
    for layer in traces.LAYERS[1:]:
        track = deepcopy(layout.children(board, "segment")[0])
        layout.get(track, "layer")[1] = layer
        board.append(track)
    with pytest.raises(ValueError, match="no route"):
        traces.Panel(board).join("X.1", "Y.1", 0.2)


def test_unsupported():
    board = maze()
    board.append(sx.loads("(zone)"))
    with pytest.raises(ValueError):
        traces.Panel(board)
