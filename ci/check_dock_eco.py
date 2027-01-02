"""Memory-only revisions of the self-authored dock snapshot."""

import os
from pathlib import Path

import pytest
import sexpdata as sx

from copperloop.dockeco.changecheck import verify

PCB, SCH, LIB, BOM = "dock.kicad_pcb", "dock.kicad_sch", "Dock.kicad_sym", "bom.csv"
FROZEN = ("sym-lib-table", "dock.kicad_pro", "host.json")
BASE = "CL31A226KPHNNNE"
A, B = "TEST-CAP-A", "TEST-CAP-B"


@pytest.fixture(scope="module")
def old():
    folder = Path(os.environ["DOCK_PROJECT"])
    return {name: (folder / name).read_bytes() for name in (PCB, SCH, LIB, BOM, *FROZEN)}


def children(node, key):
    return [v for v in node if isinstance(v, list) and v[0] == sx.Symbol(key)]


def field(node, name):
    return next(v for v in children(node, "property") if v[1] == name)


def owner(tree, view, ref):
    if view == "cache":
        tree = children(tree, "lib_symbols")[0]
    if view in ("cache", "library"):
        return next(v for v in children(tree, "symbol") if v[1].endswith("_" + ref))
    return next(v for v in children(tree, view) if field(v, "Reference")[2] == ref)


VIEWS = {"footprint": PCB, "symbol": SCH, "cache": SCH, "library": LIB}


def revise(old, parts, remove=True):
    files = old.copy()
    trees = {name: sx.loads(old[name].decode()) for name in (PCB, SCH, LIB)}
    if remove:
        trees[SCH].remove(next(v for v in children(trees[SCH], "text") if v[1].startswith("C1-C4")))
    for ref, code in parts.items():
        for view, name in VIEWS.items():
            node = owner(trees[name], view, ref)
            for key in ("Value", "MPN"):
                field(node, key)[2] = code
        files[BOM] = files[BOM].replace(f"{ref},{BASE},1".encode(), f"{ref},{code},1".encode())
    return files | {k: sx.dumps(v).encode() for k, v in trees.items()}


@pytest.fixture(scope="module")
def valid(old):
    return revise(old, {"C2": A})


@pytest.mark.parametrize(
    "parts,remove",
    [
        ({"C2": A}, False),
        ({"C2": A, "C3": BASE, "C4": A}, True),
        ({"C2": A, "C3": B, "C4": BASE + "A"}, True),
    ],
)
def test_exact_change_evidence(old, parts, remove):
    files = revise(old, parts, remove)
    original = files.copy()
    assert verify(old, files, parts) == {
        "passed": True,
        "changes": {k: {"before": BASE, "after": v} for k, v in parts.items() if v != BASE},
        "copper_sha256": "8e20eb7c1da63951021dcddd9e0bbe1c30f093b7bb1d063ca98fddd8dc0b5ceb",
        "note_removed": remove,
    }
    assert files == original


@pytest.mark.parametrize("view", VIEWS)
@pytest.mark.parametrize("mutation", ["MPN", "Value", "duplicate"])
def test_part_fields(old, valid, view, mutation):
    name = VIEWS[view]
    tree = sx.loads(valid[name].decode())
    node = owner(tree, view, "C2")
    if mutation == "duplicate":
        node.append(field(node, "Reference"))
    else:
        field(node, mutation)[2] = BASE
    with pytest.raises(ValueError):
        verify(old, valid | {name: sx.dumps(tree).encode()}, {"C2": A})


def test_batch_replacement_cannot_change_protected_c1(old):
    parts = {k: A for k in ("C2", "C3", "C4")}
    files = revise(old, parts)
    for name in (LIB, PCB, SCH):
        altered = files[name].replace(BASE.encode(), A.encode())
        with pytest.raises(ValueError):
            verify(old, files | {name: altered}, parts)


def test_no_cross_assignment(old):
    parts = {"C2": A, "C3": B}
    files = revise(old, parts)
    swapped = revise(old, {"C2": B, "C3": A})
    for name in (PCB, SCH, LIB, BOM):
        with pytest.raises(ValueError):
            verify(old, files | {name: swapped[name]}, parts)


@pytest.mark.parametrize(
    "name,key,value",
    [
        (PCB, b"(width 0.21)", b"(width 0.2)"),
        (PCB, b"(net 1)", b"(net 2)"),
        (PCB, b"202e7f1a-", b"202f7f1a-"),
        (LIB, b"C_1206_3216Metric", b"C_0805_2012Metric"),
        (SCH, b"PEN DOCK", b"REVISED"),
        (BOM, b"C2,TEST-CAP-A,1", b"C2,TEST-CAP-A,2"),
        (BOM, b"C2,TEST-CAP-A,1", b"C2,TEST-CAP-A,1\nC2,TEST-CAP-A,1"),
    ],
)
def test_protected_content(old, valid, name, key, value):
    assert key in valid[name]
    with pytest.raises(ValueError):
        verify(old, valid | {name: valid[name].replace(key, value, 1)}, {"C2": A})


def test_notes(old):
    files = revise(old, {"C2": A}, False)
    sheet = sx.loads(files[SCH].decode())
    first = children(sheet, "text")[0]
    sheet.remove(first)
    with pytest.raises(ValueError):
        verify(old, files | {SCH: sx.dumps(sheet).encode()}, {"C2": A})
    with pytest.raises(ValueError):
        verify(old, files | {SCH: files[SCH].replace(b"22 uF", b"99 uF")}, {"C2": A})


def test_file_boundary(old, valid):
    for key in FROZEN:
        with pytest.raises(ValueError):
            verify(old, valid | {key: valid[key] + b" "}, {"C2": A})
    for other in (
        valid | {"extra": b"data"},
        {k: v for k, v in valid.items() if k != PCB},
        valid | {SCH: b"("},
    ):
        with pytest.raises(ValueError):
            verify(old, other, {"C2": A})


@pytest.mark.parametrize(
    "parts",
    [
        {},
        {"C2": BASE},
        {"C1": A},
        {"C5": A},
        {"C2": None},
        {"C2": "CL10A105KO8NNNC"},
        {"C2": "x\ny"},
    ],
)
def test_bad_request(old, parts):
    with pytest.raises(ValueError):
        verify(old, old, parts)
