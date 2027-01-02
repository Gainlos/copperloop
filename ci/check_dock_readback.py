"""Read-only controls on the author's dock revision. All mutations are in memory."""

import json
import os
from pathlib import Path

import pytest
import sexpdata as sx

from copperloop.docking import readback


@pytest.fixture(scope="module")
def files():
    base = Path(os.environ["DOCK_PROJECT"])
    names = (
        "dock.kicad_pro",
        "dock.kicad_pcb",
        "dock.kicad_sch",
        "Dock.kicad_sym",
        "sym-lib-table",
        "host.json",
        "bom.csv",
    )
    return {name: (base / name).read_bytes() for name in names}


@pytest.fixture
def pcb(files):
    return sx.loads(files["dock.kicad_pcb"].decode())


def snapshot(files, pcb):
    return files | {"dock.kicad_pcb": sx.dumps(pcb).encode()}


def fields(node, key):
    return [x for x in node if isinstance(x, list) and str(x[0]) == key]


def first(node, key):
    return fields(node, key)[0]


def prop(node, name):
    return next(v for v in fields(node, "property") if v[1] == name)


def component(board, ref):
    return next(fp for fp in fields(board, "footprint") if prop(fp, "Reference")[2] == ref)


def pin(fp, n):
    return next(p for p in fields(fp, "pad") if p[1] == str(n))


def exchange(a, b):
    a[1:], b[1:] = b[1:], a[1:]


def test_authored_revision(files):
    report = readback.audit(files)
    assert report["passed"] and json.loads(json.dumps(report)) == report
    assert report["stack_um"] == [35, 200, 18, 1094, 18, 200, 35]
    assert report["thickness_um"] == 1600 and report["size_um"] == [50000, 24000]
    assert report["contacts_um"]["j2"] == [[45000, 10730], [45000, 13270]]
    assert report["pins"]["r1"] == ["SENSE", "GND"]
    assert report["pins"]["u2"][3:5] == ["SENSE", "GND"]
    assert report["adc"]["lsb_uv"] == 125 and report["adc"]["lsb_ua"] == 625
    assert sum(map(len, report["pins"].values())) == 38
    assert (report["parts"], report["segments"], report["vias"]) == (13, 44, 18)


def test_mpn(files, pcb):
    current = files
    assert readback.audit(snapshot(current, pcb)) == readback.audit(files)
    prop(component(pcb, "U2"), "MPN")[2] = "WRONG"
    with pytest.raises(ValueError, match="mpn"):
        readback.audit(snapshot(current, pcb))


def test_numeric_net_ids_and_cached_fills_are_not_evidence(files, pcb):
    for net in fields(pcb, "net"):
        if net[1]:
            net[1] += 100
    for fp in fields(pcb, "footprint"):
        for pad in fields(fp, "pad"):
            first(pad, "net")[1] += 100
    for key in ("segment", "via", "zone"):
        for x in fields(pcb, key):
            first(x, "net")[1] += 100
            first(x, "uuid")[1] = "ignored"
            for fill in fields(x, "filled_polygon"):
                x.remove(fill)
    assert readback.audit(snapshot(files, pcb)) == readback.audit(files)


@pytest.mark.parametrize(
    "field,value",
    [
        ("config", 0x08C3),
        ("config", 0x1AC3),
        ("address", 0x49),
        ("bits", 16),
        ("fs_V", 0.512),
        ("polarity", -1),
        ("polarity", True),
        ("shunt_ohm", 0.02),
        ("extra", 1),
    ],
)
def test_reject_host_drift(files, field, value):
    cfg = json.loads(files["host.json"])
    cfg[field] = value
    with pytest.raises(ValueError):
        readback.audit(files | {"host.json": json.dumps(cfg).encode()})


def test_duplicate_address_not_hidden_by_json_parser(files):
    raw = b'{"address":73,' + files["host.json"][1:]
    with pytest.raises(ValueError):
        readback.audit(files | {"host.json": raw})


@pytest.mark.parametrize(
    "damage",
    [
        "bridge",
        "foreign_trace",
        "mechanical",
        "adc_swapped",
        "adc_names",
        "shorted_return",
        "reversed_contacts",
        "number_swap",
        "pull_to_ground",
        "shunt",
        "floating_address",
        "wrong_net_code",
        "net_alias",
        "via",
        "plane",
        "layer",
        "total",
        "stack",
        "footprint_copper",
        "added_pad",
        "jumper",
        "duplicate_pin",
        "bom_exclusion",
        "connector_angle",
    ],
)
def test_board_mutations(files, pcb, damage):
    adc = component(pcb, "U2")
    port = component(pcb, "J2")
    if damage == "bridge":
        # A fresh piece of copper connects the two ends of the shunt.
        pcb.append(
            sx.loads(
                "(segment(start 118.3375 83.27)(end 120.1625 83.27)"
                '(layer "F.Cu")(net 1)(width 0.2))'
            )
        )
    elif damage == "foreign_trace":
        first(first(pcb, "segment"), "end")[1:] = [125, 83.27]
    elif damage == "mechanical":
        first(first(pcb, "gr_rect"), "end")[1] = 129.5
    elif damage == "adc_swapped":
        exchange(first(pin(adc, 4), "net"), first(pin(adc, 5), "net"))
    elif damage == "adc_names":
        exchange(first(pin(adc, 4), "pinfunction"), first(pin(adc, 5), "pinfunction"))
    elif damage == "shorted_return":
        first(pin(port, 2), "net")[1:] = [1, "GND"]
    elif damage == "reversed_contacts":
        exchange(first(pin(port, 1), "at"), first(pin(port, 2), "at"))
    elif damage == "number_swap":
        exchange(first(pin(adc, 4), "at"), first(pin(adc, 5), "at"))
    elif damage == "pull_to_ground":
        first(pin(component(pcb, "R2"), 2), "net")[1:] = [1, "GND"]
    elif damage == "shunt":
        prop(component(pcb, "R1"), "Value")[2] = prop(component(pcb, "R3"), "Value")[2]
    elif damage == "floating_address":
        first(pin(adc, 1), "net")[1:] = [6, "VOUT"]
    elif damage == "wrong_net_code":
        first(pin(port, 2), "net")[1] = 1
    elif damage == "net_alias":
        pcb.append(sx.loads('(net 12 "GND")'))
    elif damage == "via":
        pcb.remove(first(pcb, "via"))
    elif damage == "plane":
        first(first(pcb, "zone"), "net")[1] = 4
    elif damage == "layer":
        first(adc, "layer")[1] = "B.Cu"
    elif damage == "total":
        first(first(pcb, "general"), "thickness")[1] = 1.59
    elif damage == "stack":
        stack = fields(first(first(pcb, "setup"), "stackup"), "layer")
        first(stack[1], "thickness")[1] = 0.19
        first(stack[5], "thickness")[1] = 0.21
    elif damage == "footprint_copper":
        first(first(port, "fp_line"), "layer")[1] = "F.Cu"
    elif damage == "added_pad":
        port.append(pin(port, 2))
    elif damage == "jumper":
        pcb.append(sx.loads('(gr_line (start 118 83)(end 125 83)(layer "F.Cu"))'))
    elif damage == "duplicate_pin":
        pin(adc, 2)[1] = "4"
    elif damage == "bom_exclusion":
        first(adc, "attr").append(sx.Symbol("exclude_from_bom"))
    elif damage == "connector_angle":
        first(port, "at").append(180)
    with pytest.raises(ValueError):
        readback.audit(snapshot(files, pcb))


def test_delivery_and_bom_are_bound(files):
    for name in files:
        missing = files.copy()
        missing.pop(name)
        with pytest.raises(ValueError):
            readback.audit(missing)
    doc = files["bom.csv"]
    for altered in (
        doc.replace(b"WSL0805R2000FEA", b"1206W4F4701T5E"),
        doc.replace(b",1\n", b",2\n", 1),
        doc + doc.splitlines(keepends=True)[1],
        b"bad",
    ):
        with pytest.raises(ValueError):
            readback.audit(files | {"bom.csv": altered})
    with pytest.raises(ValueError):
        readback.audit(files | {"../host.json": b"{}"})
