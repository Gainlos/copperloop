"""Host-only structural tests of the synthetic 3.3 V monitor projects."""

import csv
import io
import json

import pytest
import sexpdata

from copperloop.comparator import assembly

PUSH = ["TLV7031DBVR", 100, 100, 330, 0]
OPEN = ["TLV7041DBVR", 100, 100, 330, 10]


def items(node, tag):
    return [n for n in node if isinstance(n, list) and str(n[0]) == tag]


def one(node, tag):
    (result,) = items(node, tag)
    return result


def sheet(files, path):
    return sexpdata.loads(files[path].decode())


def fields(obj):
    return {row[1]: row[2] for row in items(obj, "property")}


def refs(tree, kind):
    members = items(tree, kind)
    by_ref = {fields(row)["Reference"]: row for row in members}
    assert len(by_ref) == len(members)
    return by_ref


@pytest.mark.parametrize(
    "design",
    [
        None,
        [],
        tuple(PUSH),
        PUSH + [0],
        PUSH[:-1],
        [0, *PUSH[1:]],
        ["TLV7031SDBVR", *PUSH[1:]],
        ['TLV7031DBVR")', *PUSH[1:]],
        [PUSH[0], True, *PUSH[2:]],
        [PUSH[0], 100, 100.0, 330, 0],
        [PUSH[0], 100, 100, 229, 10],
        [*PUSH[:-1], False],
        [*PUSH[:-1], 0.0],
        [*PUSH[:-1], 10.0],
        [*PUSH[:-1], "2.2"],
        [*PUSH[:-1], float("nan")],
        [*PUSH[:-1], 2.199999999],
        [*PUSH[:-1], []],
    ],
)
def test_strict_design_values(design):
    with pytest.raises(ValueError):
        assembly.emit(design)


def test_source_is_a_fresh_complete_project():
    a = assembly.source()
    b = assembly.source()
    assert a.paths == {
        "pcb": "comparator.kicad_pcb",
        "schematic": "comparator.kicad_sch",
        "project": "comparator.kicad_pro",
    }
    assert a.source() == b.source() and a.snapshot == assembly.emit(PUSH)
    assert a.paths is not b.paths and a.snapshot is not b.snapshot
    assert set(a.snapshot) == {
        "comparator.kicad_pcb",
        "comparator.kicad_sch",
        "comparator.kicad_pro",
        "bom.csv",
        "fp-lib-table",
        "sym-lib-table",
        "Compass.kicad_sym",
        *(
            f"Compass.pretty/{kind}.kicad_mod"
            for kind in ("C0603", "R0603", "Header4", "SOT23_5_DBV")
        ),
    }
    for table, ext in (("sym", "kicad_sym"), ("fp", "pretty")):
        lib = one(sheet(a.snapshot, table + "-lib-table"), "lib")
        assert one(lib, "name")[1] == "Compass"
        assert one(lib, "uri")[1] == "$" + "{KIPRJMOD}/Compass." + ext
    settings = json.loads(a.snapshot["comparator.kicad_pro"])
    assert set(settings["board"]["design_settings"]) == {"rules"}
    assert settings["board"]["design_settings"]["rules"]["min_clearance"] == 0.2
    assert set(settings) == {"board", "meta", "net_settings"}


@pytest.mark.parametrize(
    "design", [PUSH, OPEN, [OPEN[0], 82, 110, 270, 0], [PUSH[0], 120, 91, 430, 2.2]]
)
def test_instance_links_values_and_bom(design):
    files = assembly.emit(design)
    sch = sheet(files, "comparator.kicad_sch")
    pcb = sheet(files, "comparator.kicad_pcb")
    parts = refs(sch, "symbol")
    lands = refs(pcb, "footprint")
    values = {"J1": "Monitor", "U1": design[0], "C1": "100nF"}
    values.update({f"R{i}": f"{k}k" for i, k in enumerate(design[1:], 1) if k})
    nets = {
        "J1": ["VDD", "GND", "SENSE", "OUT"],
        "U1": ["OUT", "GND", "REF", "SENSE", "VDD"],
        "R1": ["VDD", "REF"],
        "R2": ["REF", "GND"],
        "R3": ["OUT", "REF"],
        "C1": ["VDD", "GND"],
        "R4": ["VDD", "OUT"],
    }
    assert set(parts) == set(lands) == set(values)
    bom = csv.reader(io.StringIO(files["bom.csv"].decode()))
    assert next(bom) == ["reference", "value", "footprint", "quantity", "populate"]
    assert sorted(bom) == [[ref, values[ref], lands[ref][1], "1", "yes"] for ref in sorted(values)]
    for ref, component in parts.items():
        land = lands[ref]
        assert fields(component)["Footprint"] == land[1]
        assert one(land, "path")[1] == "/" + one(component, "uuid")[1]
        assert fields(component)["Value"] == fields(land)["Value"] == values[ref]
        assert str(one(component, "dnp")[1]) == "no"
        assert str(one(component, "in_bom")[1]) == "yes"
        pins = items(land, "pad")
        assert [p[1] for p in pins] == list(map(str, range(1, len(pins) + 1)))
        assert [one(p, "net")[1] for p in pins] == nets[ref]
    assert one(parts["U1"], "lib_id")[1] == "Compass:" + design[0]
    assert lands["U1"][1] == "Compass:SOT23_5_DBV"
    u = next(x for x in items(one(sch, "lib_symbols"), "symbol") if x[1] == "Compass:" + design[0])
    pins = [pin for unit in items(u, "symbol") for pin in items(unit, "pin")]
    assert [one(p, "name")[1] for p in pins] == ["OUT", "VEE", "IN+", "IN-", "VCC"]
    assert str(pins[0][1]) == ("open_collector" if design[0] == OPEN[0] else "output")


def test_r4_removes_both_branches_and_all_references():
    files = assembly.emit([OPEN[0], 100, 100, 330, 0])
    assert all(b"R4" not in b for b in files.values())

    def routes(project):
        return {
            (one(s, "net")[1], tuple(one(s, "start")[1:]), tuple(one(s, "end")[1:]))
            for s in items(sheet(project, "comparator.kicad_pcb"), "segment")
        }

    absent, present = routes(files), routes(assembly.emit(OPEN))
    assert absent < present
    assert present - absent == {
        ("VDD", (110.175, 104.75), (110.175, 106.3)),
        ("OUT", (111.825, 106.3), (111.825, 109.05)),
    }
    assert routes(assembly.emit(PUSH)) == absent


def test_dbv_land_and_decoupling_geometry():
    pcb = sheet(assembly.emit(OPEN), "comparator.kicad_pcb")
    lands = refs(pcb, "footprint")
    u = lands["U1"]
    assert one(u, "at")[1:] == [115, 110, 0]
    assert one(u, "layer")[1] == one(lands["C1"], "layer")[1] == "F.Cu"
    pads = items(u, "pad")
    assert [one(p, "at")[1:3] for p in pads] == [
        [-1.30, -0.95],
        [-1.30, 0],
        [-1.30, 0.95],
        [1.30, 0.95],
        [1.30, -0.95],
    ]
    for pad in pads:
        assert one(pad, "size")[1:] == [1.1, 0.6]
        assert str(pad[3]) == "roundrect"
        assert one(pad, "roundrect_rratio")[1] * 0.6 == pytest.approx(0.05)
    assert one(lands["C1"], "at")[1:] == [115.475, 107, 180]
    assert one(items(lands["C1"], "pad")[0], "at")[1:3] == [-0.825, 0]
    links = [s for s in items(pcb, "segment") if one(s, "start")[1:] == [116.3, 107]]
    (direct,) = links
    assert one(direct, "end")[1:] == [116.3, 109.05]
    assert one(direct, "net")[1] == "VDD" and one(direct, "layer")[1] == "F.Cu"
    assert len(items(pcb, "via")) == 3
    assert all(one(via, "net")[1] == "GND" for via in items(pcb, "via"))
    zone = one(pcb, "zone")
    assert one(zone, "layer")[1] == "B.Cu" and one(zone, "net")[1] == "GND"
    assert [row[1] for row in one(pcb, "layers")[1:] if row[1].endswith(".Cu")] == ["F.Cu", "B.Cu"]
