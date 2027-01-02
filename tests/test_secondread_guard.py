"""Synthetic-only pre-native guard tests, no board cache or native programs."""

from uuid import UUID

import pytest
from sexpdata import Symbol, dumps, loads

from copperloop.secondread.guard import inspect
from copperloop.transferlab import board, complete, exporter, schematic
from copperloop.transferlab.contract import JOBS

PATHS = dict(
    pcb="hw/example.kicad_pcb", schematic="hw/example.kicad_sch", project="hw/example.kicad_pro"
)
SCH = PATHS["schematic"]
PCB = PATHS["pcb"]
PROJECT = PATHS["project"]
SYMS = "hw/sym-lib-table"
FPS = "hw/fp-lib-table"
BOM = "monitor-bom.csv"
OLD_TABLE = b'(sym_lib_table (version 7) (lib (name "old") (type "KiCad") (uri "old.kicad_sym") (options "") (descr "")))'
BASE = {
    SCH: b"""(kicad_sch
        (version 20260101)
        (uuid "00000000-0000-4000-8000-000000000001")
        (lib_symbols (symbol "Device:R" (property "Value" "R")))
        (symbol (lib_id "Device:R") (uuid "00000000-0000-4000-8000-000000000002")
          (property "Reference" "R9")
          (property "Value" "10k")
          (instances (project "test" (path "/old" (reference "R9") (unit 1)))))
        (wire (pts (xy 5 6) (xy 7 8)) (uuid "00000000-0000-4000-8000-000000000003"))
        (label "OLD" (at 5 6 0) (uuid "00000000-0000-4000-8000-000000000004"))
    )""",
    PCB: b"""(kicad_pcb
        (version 20260101)
        (setup (pad_to_mask_clearance 0.01))
        (footprint "old" (at 32 33) (uuid "00000000-0000-4000-8000-000000000005")
            (property "Reference" "R9") (property "Value" "10k")
            (pad "1" smd rect (net "GND") (uuid "00000000-0000-4000-8000-000000000006")))
        (segment (start 5 6) (end 6 7) (width 0.25) (net "OLD")
            (uuid "00000000-0000-4000-8000-000000000007"))
        (zone (net "GND") (filled_polygon (pts (xy 4 6) (xy 6 7) (xy 8 9))))
        (gr_line (start 1 1) (end 1 3) (layer "Edge.Cuts"))
    )""",
    PROJECT: b'{"rules":{}}',
    SYMS: OLD_TABLE,
    "hw/old.kicad_sym": b"old symbol file",
    "hw/example.kicad_dru": b"old constraints",
}


def fixture(job="PWR05-pull", *, metadata=True, initial=BASE):
    channels = [
        dict(
            origin=[112 + 12 * i, 92, 0],
            sign=1,
            tap=[110 + 12 * i, 92],
            via=True,
            stub=None,
            bends=[],
            series_k=220,
            shunt_k=470,
        )
        for i in range(len(JOBS[job]))
    ]
    after = initial.copy()
    for name, kind in ((SYMS, "sym"), (FPS, "fp")):
        after[name] = exporter.table(initial.get(name, b""), kind)
    after.update({"hw/" + k: v for k, v in (board.libraries() | schematic.libraries()).items()})
    after[SCH] = schematic.add(initial[SCH], job, channels)
    after[PCB] = board.add(initial[PCB], list(JOBS[job]), channels)
    if metadata:
        after[PCB] = complete.metadata(after[PCB], job, channels)
    after[BOM] = exporter.order(job, channels)
    return after


def check(after, job="PWR05-pull", before=BASE):
    snapshots = before.copy(), after.copy()
    report = inspect(before, after, PATHS, job)
    assert (before, after) == snapshots
    assert type(report["passed"]) is bool and type(report["unresolved"]) is bool
    assert all(type(v) is bool for v in report["checks"].values())
    assert report["passed"] == all(report["checks"].values()) == (not report["issues"])
    return report


@pytest.mark.parametrize("job", JOBS)
@pytest.mark.parametrize("metadata", [True, False])
def test_synthetic_monitor(job, metadata):
    report = check(fixture(job, metadata=metadata), job)
    assert report["passed"], report


def test_reordering_and_new_ids():
    after = fixture()
    for path in (SCH, PCB, SYMS, FPS):
        root = loads(after[path].decode())
        for obj in root[1:]:
            if obj[0] == Symbol("lib_symbols"):
                obj[1:] = reversed(obj[1:])
            if obj[0] == Symbol("via"):
                (uid,) = [v for v in obj[1:] if v[0] == Symbol("uuid")]
                uid[1] = str(UUID(int=9876, version=4))
        root[1:] = reversed(root[1:])
        after[path] = dumps(root).encode()
    after[PCB] = after[PCB].replace(b"(width 0.25)", b"(width 0.2500)")
    report = check(after)
    assert report["passed"], report


@pytest.mark.parametrize(
    "key,a,b,code",
    [
        (SCH, b'"10k"', b'"15k"', "changed_old_schematic"),
        (SCH, b'"OLD"', b'"NEW"', "changed_old_schematic"),
        (SCH, b"(xy 5 6)", b"(xy 6 6)", "changed_old_schematic"),
        (SCH, b'(property "Value" "R")', b'(property "Value" "x")', "embedded_library"),
        (PCB, b'"10k"', b'"0k"', "changed_old_pcb"),
        (PCB, b"(at 32 33)", b"(at 45 33)", "changed_old_pcb"),
        (PCB, b"(width 0.25)", b"(width 0.250000000000000001)", "changed_old_pcb"),
        (PCB, b"(pad_to_mask_clearance 0.01)", b"(pad_to_mask_clearance 0)", "changed_old_pcb"),
        (PCB, b"(xy 4 6)", b"(xy 4 2)", "changed_old_pcb"),
        (PCB, b"(end 1 3)", b"(end 1 4)", "changed_old_pcb"),
        (PCB, b'000000000007"', b'000000000070"', "changed_old_pcb"),
        (PROJECT, b"{}", b'{"edited":true}', "changed_immutable_file"),
        ("hw/old.kicad_sym", b"old", b"new", "changed_immutable_file"),
        ("hw/example.kicad_dru", b"old", b"new", "changed_immutable_file"),
        (SYMS, b'"old.kicad_sym"', b'"evil"', "library_table"),
        (FPS, b"/CopperLoop.pretty", b"/../../other.pretty", "library_table"),
        (FPS, b'(options "")', b'(options "extra")', "library_table"),
        ("hw/CopperLoop.kicad_sym", b'"R0603"', b'"edited"', "changed_library"),
        ("hw/CopperLoop.pretty/TP15.kicad_mod", b"1.5 1.5", b"2 2", "changed_library"),
        (PCB, b"(attr smd)", b'(attr smd) (model "foreign")', "unexpected_nested_object"),
        (PCB, b'"B.SilkS"', b'"Edge.Cuts"', "unexpected_layer"),
        (SCH, b"(in_bom yes)", b"(in_bom no)", "embedded_library"),
    ],
)
def test_denied_changes(key, a, b, code):
    after = fixture()
    assert a in after[key]
    after[key] = after[key].replace(a, b, 1)
    result = check(after)
    assert code in result["issues"] and not result["unresolved"], result


@pytest.mark.parametrize(
    "extra",
    [
        "hw/repair.py",
        "channels.json",
        "../run.sh",
        "/tmp/x",
        "hw//extra",
        "HW/EXAMPLE.KICAD_PCB",
        "hw/CopperLoop.pretty/evil.kicad_mod",
        "hw/../payload",
        "hw\\readme",
    ],
)
def test_file_scope(extra):
    assert not check(fixture() | {extra: b"extra"})["passed"]


@pytest.mark.parametrize("missing", [BOM, SYMS, PROJECT, "hw/old.kicad_sym"])
def test_missing(missing):
    after = fixture()
    del after[missing]
    assert "file_scope" in check(after)["issues"]


@pytest.mark.parametrize(
    "key,suffix",
    [
        (PCB, b'(zone (net "OLD"))'),
        (SCH, b'(sheet (property "Sheetfile" "host.kicad_sch"))'),
        (SYMS, b'(lib (name "old") (uri "new"))'),
        (FPS, b'(lib (name "CopperLoop") (uri "new"))'),
    ],
)
def test_extra_objects(key, suffix):
    after = fixture()
    after[key] = after[key].rstrip()[:-1] + suffix + b")"
    result = check(after)
    assert not result["passed"] and not result["unresolved"], result


def test_uuid_collision_with_old_pad():
    after = fixture()
    root = loads(after[PCB].decode())
    (via,) = [v for v in root[1:] if v[0] == Symbol("via")]
    (ident,) = [v for v in via[1:] if v[0] == Symbol("uuid")]
    ident[1] = str(UUID(int=6, version=4))
    after[PCB] = dumps(root).encode()
    assert "reused_identity" in check(after)["issues"]


@pytest.mark.parametrize(
    "bad", [b"(", b"()", b"(kicad_sch) (extra)", b"\xff", b"(" * 100 + b")" * 100]
)
def test_unsupported_syntax_does_not_pass(bad):
    result = check(fixture() | {SCH: bad})
    assert not result["passed"] and result["unresolved"]


@pytest.mark.parametrize(
    "key,a,b",
    [
        (SCH, b"MONITOR  1   /   SCL", b"file:///other"),
        (SCH, b'property "Footprint" "CopperLoop:R0603"', b'property "Footprint" "external:R0603"'),
        (PCB, b'property "Value" "220k"', b'property "Value" "${OTHER}"'),
        (PCB, b'property "Datasheet" ""', b'property "Datasheet" "file:///other"'),
    ],
)
def test_reject_delegated_lookup_fields(key, a, b):
    after = fixture()
    assert a in after[key]
    after[key] = after[key].replace(a, b, 1)
    result = check(after)
    assert not result["passed"] and not result["unresolved"], result


def test_preexisting_file_occupies_library_directory():
    before = BASE | {"hw/CopperLoop.pretty": b"existing file"}
    after = fixture(initial=before)
    assert "path_collision" in check(after, before=before)["issues"]


def test_old_reference_collision():
    after = fixture()
    before = BASE.copy()
    for snapshot in (before, after):
        snapshot[SCH] = snapshot[SCH].replace(b'"R9"', b'"TP701"')
    assert "existing_reference" in check(after, before=before)["issues"]


def test_new_symbol_ids_are_not_pinned_but_links_must_follow():
    after = fixture()
    root = loads(after[SCH].decode())
    sym = next(
        s
        for s in root[1:]
        if s[0] == Symbol("symbol")
        and any(
            isinstance(p, list) and p[:3] == [Symbol("property"), "Reference", "R701"]
            for p in s[1:]
        )
    )
    old = next(t[1] for t in sym[1:] if t[0] == Symbol("uuid")).encode()
    fresh = str(UUID(int=900, version=4)).encode()
    after[SCH] = after[SCH].replace(old, fresh)
    assert "symbol_link" in check(after)["issues"]
    after[PCB] = after[PCB].replace(old, fresh)
    verdict = check(after)
    assert verdict["passed"], verdict
    after[PCB] = after[PCB].replace(fresh, b"00000000-0000-4000-8000-000000000002")
    assert "symbol_link" in check(after)["issues"]


@pytest.mark.parametrize(
    "old,new",
    [
        (b'(project "test" (path "/00000000', b'(project "other" (path "/00000000'),
        (b'(reference "R701")', b'(reference "R9")'),
        (b'(path "/00000000', b'(path "/10000000'),
    ],
)
def test_schematic_instance_hijack(old, new):
    after = fixture()
    assert old in after[SCH]
    after[SCH] = after[SCH].replace(old, new, 1)
    result = check(after)
    assert "symbol_instance" in result["issues"], result


def test_project_in_root_both_tables_added():
    before = BASE.copy()
    del before[SYMS]
    after = fixture(initial=before)

    def strip(values):
        return {k.removeprefix("hw/"): v for k, v in values.items()}

    result = inspect(
        strip(before),
        strip(after),
        {k: v.removeprefix("hw/") for k, v in PATHS.items()},
        "PWR05-pull",
    )
    assert result["passed"], result


def test_raw_board_rejects_removed_objects_and_repeated_ids():
    for duplicate, code in ((False, "changed_old_pcb"), (True, "reused_identity")):
        after = fixture()
        root = loads(after[PCB].decode())
        segment = next(obj for obj in root[1:] if obj[0] == Symbol("segment"))
        if duplicate:
            root.append(segment)
        else:
            root.remove(segment)
        after[PCB] = dumps(root).encode()
        assert code in check(after)["issues"]


@pytest.mark.parametrize("key", [SYMS, FPS])
def test_table_cannot_grant_extra_options(key):
    after = fixture()
    after[key] = after[key].replace(b'(options "")', b'(options "") (options "extra")', 1)
    assert "library_table" in check(after)["issues"]
