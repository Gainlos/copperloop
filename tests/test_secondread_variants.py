"""Tiny invented native fragments. No project, selector, CLI or grader dependency."""

import csv
import io
from uuid import NAMESPACE_OID, UUID, uuid5

import pytest
from sexpdata import Symbol, loads

from copperloop.secondread.variants import generate

PCB, SCH, BOM = "nested/demo.kicad_pcb", "nested/demo.kicad_sch", "monitor-bom.csv"
PATHS = dict(pcb=PCB, schematic=SCH, project="nested/demo.kicad_pro")


def uid(name):
    return str(uuid5(NAMESPACE_OID, name))


def tiny(load="R1", source="/CC1", value="5.1k", vertical=False):
    def part(ref, v, first, second):
        # Quotes, parentheses and repeat values are intentional. Never edit notes.
        fields = (
            f'(property "Reference" "{ref}")\n'
            f'(property "Value"\n  "{v}" (at 0 0))'
            f'(property "Note" "hold (\\"{v}\\") ; )")'
        )
        return (
            f'(footprint "Tiny" (uuid "{uid(ref + "fp")}") (path "/{uid(ref)}")'
            f'{fields}(pad "1" smd (net "{first}"))(pad "2" smd (net "{second}")))',
            f'(symbol (uuid "{uid(ref)}") {fields}(instances (project "demo" '
            f'(path "/{uid("root")}" (reference "{ref}")))))',
        )

    devices = [
        part(load, value, source, "GND" if value == "5.1k" else "+3V3"),
        part("R701", "220k", source, "/PROBE0"),
        part("R702", "820k", "GND", "/PROBE0"),
        part("R703", "220k", "input2", "/PROBE1"),
    ]
    start = "14.250128 4.5" if vertical else "12.000128 2.25"
    pcb = "(kicad_pcb\n" + "\n".join(d[0] for d in devices)
    pcb += (
        f"\n(segment (start {start})(end 14.250128 2.25) (width 0.2) "
        f'(layer "B.Cu") (net "/PROBE0") (uuid "{uid("line")}"))'
        f"\n(segment (start 0 10)(end 20 10) (width 0.2) "
        f'(layer "B.Cu") (net "/PROBE1") (uuid "{uid("other")}")))'
    )
    sch = (
        f'(kicad_sch (uuid "{uid("root")}")'
        '(lib_symbols (symbol "Tiny" (property "Reference" "R701")))\n'
        + "\n".join(d[1] for d in devices)
        + ")\n"
    )
    return {
        PCB: pcb.encode(),
        SCH: sch.encode(),
        PATHS["project"]: b"unchanged",
        "nested/sym-lib-table": b"unchanged",
        BOM: (
            b"reference,value,footprint,quantity,populate\r\n"
            b'R701,220k,"0603,resistor",1,yes\r\n'
            b'R702,820k,"0603,resistor",1,yes\r\n'
            b"TP701,MON1,TP15,1,no\r\n"
        ),
    }


def nodes(doc, tag):
    return [e for e in doc if isinstance(e, list) and e[0] == Symbol(tag)]


def field(doc, tag):
    [row] = nodes(doc, tag)
    return row[1:]


def parts(sample, path):
    out = {}
    for obj in nodes(loads(sample[path].decode()), "footprint" if path == PCB else "symbol"):
        fields = {f[1]: f[2] for f in nodes(obj, "property")}
        out[fields["Reference"]] = (fields, obj)
    return out


def rows(sample):
    return {r["reference"]: r for r in csv.DictReader(io.StringIO(sample[BOM].decode()))}


@pytest.mark.parametrize(
    "old,source,value,vertical",
    [
        ("R1", "Net-(J1-CC1)", "5.1k", False),
        ("R2", "/CC1", "5.1k", True),
        ("R6", "Net-(U3-GPIO9)", "10k", True),
        ("R9", "/SCL", "10k", False),
    ],
)
def test_native_pairs(old, source, value, vertical):
    files = tiny(old, source, value, vertical)
    original = files.copy()
    v = generate(files, PATHS)
    assert files == original
    assert generate(files | {"channels.json": b"not even JSON"}, PATHS) == v
    assert len({tuple(sorted(f.items())) for f in v.values()}) == 6
    for sample in v.values():
        assert sample.keys() == files.keys()
        assert sample[PATHS["project"]] == sample["nested/sym-lib-table"] == b"unchanged"
        for p in [PCB, SCH]:
            assert parts(sample, p)["R703"] == parts(files, p)["R703"]
            assert parts(sample, p)[old][0]["Note"] == parts(files, p)[old][0]["Note"]

    # A UUID bijection, preserving parent sheet and target symbol linkage.
    for key in ("uuid_ok", "uuid_bad"):
        variant = v[key]
        sch = parts(variant, SCH)["R701"][1]
        fp = parts(variant, PCB)["R701"][1]
        [symbol_id] = field(sch, "uuid")
        [fp_id] = field(fp, "uuid")
        assert UUID(symbol_id) != UUID(uid("R701"))
        assert UUID(fp_id) != UUID(uid("R701fp"))
        assert field(fp, "path") == ["/" + symbol_id]
        assert field(loads(variant[SCH].decode()), "uuid") == [uid("root")]
        expected = "220k" if key.endswith("_ok") else "2200k"
        assert rows(variant)["R701"]["value"] == expected
        for p in [PCB, SCH]:
            assert parts(variant, p)["R701"][0]["Value"] == expected
            assert parts(variant, p)["R702"] == parts(files, p)["R702"]

    # Reordering leaves every part and row intact. One bad assembly flag only.
    for p in [PCB, SCH]:
        assert parts(v["order_ok"], p) == parts(files, p)
        assert list(parts(v["order_ok"], p))[1:3] == ["R702", "R701"]
        assert v["order_bad"][p] == v["order_ok"][p]
    assert rows(v["order_ok"]) == rows(files)
    assert list(rows(v["order_ok"]))[:2] == ["R702", "R701"]
    assert v["order_bad"][BOM] == v["order_ok"][BOM].replace(
        b'R701,220k,"0603,resistor",1,yes', b'R701,220k,"0603,resistor",1,no'
    )

    # Two segments cover the old segment in order, exactly and without overlap.
    base, other = nodes(loads(files[PCB].decode()), "segment")
    assert v["split_ok"][SCH] == files[SCH]
    for key in ("split_ok", "split_bad"):
        variant = v[key]
        a, b, untouched = nodes(loads(variant[PCB].decode()), "segment")
        assert untouched == other
        assert field(a, "start") == field(base, "start")
        assert field(b, "end") == field(base, "end")
        mid = [14.250128, 3.375] if vertical else [13.125128, 2.25]
        assert field(a, "end") == field(b, "start") == mid
        for prop in ["width", "layer", "net"]:
            assert field(a, prop) == field(b, prop) == field(base, prop)
        assert field(a, "uuid") == field(base, "uuid") != field(b, "uuid")
        assert variant[BOM] == files[BOM]
        for p in (PCB, SCH):
            assert parts(variant, p)[old][0]["Value"] == (value if key == "split_ok" else "100k")
            assert parts(variant, p)["R701"] == parts(files, p)["R701"]


@pytest.mark.parametrize(
    "path,old,new,error",
    [
        (PCB, b"12.000128", b"12.000129", "no_exact_split"),
        (PCB, uid("R701").encode(), uid("other").encode(), "broken_symbol_link"),
        (SCH, b'"R703"', b'"R701"', "duplicate_reference"),
        (SCH, b'"5.1k"', b'"8.2k"', "protected_load_mismatch"),
        (BOM, b"R702", b"R701", "bill_reference"),
        (PCB, b'"R1"', b'"R88"', "protected_load"),
        (PCB, b'"GND"', b'"AGND"', "monitor_nets"),
        (SCH, b"(kicad_sch", b"((kicad_sch", "unbalanced_expression"),
    ],
)
def test_refuse_ambiguous_or_unrepresentable_input(path, old, new, error):
    files = tiny()
    files[path] = files[path].replace(old, new)
    with pytest.raises(ValueError, match=error):
        generate(files, PATHS)


def test_refuse_nonfixture_load_and_duplicate_coupling():
    files = tiny("R1", "/CC1", "47k")
    with pytest.raises(ValueError, match="unexpected_legacy_load"):
        generate(files, PATHS)
    files = tiny()
    files[PCB] = files[PCB].replace(b'"R703"', b'"R6"').replace(b'"input2"', b'"/CC1"')
    with pytest.raises(ValueError, match="protected_load"):
        generate(files, PATHS)


def test_reverse_native_item_order_still_scoped_to_the_same_part():
    files = tiny()
    rev = generate(files, PATHS)["order_ok"]
    variants = generate(rev, PATHS)
    assert variants["order_ok"] == files
    assert parts(variants["uuid_bad"], PCB)["R701"][0]["Value"] == "2200k"
    assert rows(variants["order_bad"])["R701"]["populate"] == "no"
