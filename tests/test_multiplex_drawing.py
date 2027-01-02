"""Pure checks plus an explicit offline native test for the two synthetic sheets."""

import csv
import re

import pytest
from sexpdata import Symbol, loads

from copperloop.multiplex import carrier, drawing


def _children(node, key):
    return [v for v in node[1:] if type(v) is list and v and v[0] == Symbol(key)]


def _child(node, key):
    (found,) = _children(node, key)
    return found


CASES = [["shunt", 120, 330, 1800, 220], ["isolated", 68, 150, 39, 150]]


@pytest.mark.parametrize("design", CASES)
def test_drawing_library_topology_and_reversible_insertions(design):
    original = carrier.files()
    result = drawing.extend(original, design)
    assert result == drawing.extend(carrier.files(), design)
    assert original == carrier.files()
    for k in original:
        if k not in (carrier.SCH, "fp-lib-table", "sym-lib-table"):
            assert result[k] == original[k]
    assert set(result) - original.keys() == {"Twin.kicad_sym", "monitor-bom.csv"}
    for t in ("sym", "fp"):
        key = f"{t}-lib-table"
        entries = _children(loads(result[key].decode()), "lib")
        assert [_child(e, "name")[1] for e in entries] == ["Carrier", "Twin"]
        assert _child(entries[-1], "uri")[1].startswith("${KIPRJMOD}/Twin.")
    before = loads(original[carrier.SCH].decode())
    sheet = loads(result[carrier.SCH].decode())
    ids = re.findall(rb'\(uuid "([a-f0-9-]+)"', result[carrier.SCH])
    assert len(set(ids)) == len(ids)
    for obj in before[1:]:
        if obj[0] != Symbol("lib_symbols"):
            assert obj in sheet[1:]
    old = _children(_child(before, "lib_symbols"), "symbol")
    parts = _children(_child(sheet, "lib_symbols"), "symbol")
    assert parts[3:] == old
    new = _children(loads(result["Twin.kicad_sym"].decode()), "symbol")
    assert {n[1]: n[2:] for n in parts[:3]} == {"Twin:" + n[1]: n[2:] for n in new}
    assert {n[1] for n in new} == {"C0603", "R0603", "TP15"}
    labels = [e[1] for e in _children(sheet, "global_label")]
    assert labels.count("M") == int(design[0] == "isolated")
    assert labels.count("P") == 1
    rows = list(csv.reader(result["monitor-bom.csv"].decode().splitlines()))
    assert rows[0] == ["reference", "value", "footprint", "quantity", "populate"]
    assert [row[0] for row in rows[1:]] == ["R3", "R4", "R5", "C1", "TP1"]
    for symbol, row in zip(_children(sheet, "symbol")[3:], rows[1:], strict=True):
        fields = {r[1]: r[2] for r in _children(symbol, "property")}
        assert row == [
            fields["Reference"],
            fields["Value"],
            fields["Footprint"],
            "1",
            "no" if fields["Reference"] == "TP1" else "yes",
        ]
        assert str(_child(symbol, "in_bom")[1]) == row[-1]
        assert _child(symbol, "uuid")[1] == carrier.uid("symbol", row[0])
        assert (
            _child(_child(_child(symbol, "instances"), "project"), "path")[1] == "/" + carrier.ROOT
        )
    with pytest.raises(ValueError, match="sheet_collision"):
        drawing.extend(result, design)


@pytest.mark.parametrize(
    "bad",
    [
        [],
        ["unknown", 10, 20, 30, 100],
        ["shunt", 100.0, 220, 2200, 100],
        ["isolated", False, 10, 10, 100],
        ["shunt", 110, 220, 2200, 100],
        ["isolated", 68, 150, 39, 151],
        ["shunt", 10, 10, 2700, 100],
    ],
)
def test_invalid_design_is_rejected(bad):
    with pytest.raises(ValueError, match="monitor_design"):
        drawing.extend(carrier.files(), bad)
