"""In-memory v47 exports built on a made-up single sheet with a legacy resistor."""

import json
from copy import deepcopy
from hashlib import sha256
from types import SimpleNamespace

import pytest

from copperloop.blind.workorder import canonical
from copperloop.reprobe import changes
from copperloop.transferlab import complete, contract

SCH = "kit/fake.kicad_sch"
PCB = "kit/fake.kicad_pcb"
PRO = "kit/fake.kicad_pro"
PLAN = "channels.json"
BILL = "monitor-bom.csv"
CC = "CTL01-cc"


def original():
    return SimpleNamespace(
        paths={"project": PRO, "schematic": SCH, "pcb": PCB},
        snapshot={
            PRO: b'{"constraints":42}\n',
            SCH: b"""(kicad_sch (uuid "synthetic") (lib_symbols)
(symbol (lib_id "Device:R") (property "Reference" "R1") (property "Value" "220k")
(instances (project "fake")))
(text "R701 and 220k on the old drawing")
)\r\n""",
            PCB: b"""(kicad_pcb
(footprint "Demo:R" (property "Reference" "R1") (property "Value" "220k"))
(segment (start 1 2) (end 1 4) (width 0.25) (net "old"))
)\r\n""",
            "COPYING": b"Example only\n",
        },
    )


def pair(job=CC, active=0, update=None):
    x, y, *_ = contract.BOUNDS[job.split("-")[0]]
    cells = [
        {
            "origin": [x + 5, y + 5 + i * 6, 90 * i],
            "sign": 1,
            "tap": [x + 2, y + 5 + i * 6],
            "via": False,
            "stub": None,
            "bends": [],
            "series_k": 220,
            "shunt_k": 1200,
        }
        for i in range(len(contract.JOBS[job]))
    ]
    before = complete.compile_files(original(), job, cells)
    cells[active].update({"series_k": 1000, "shunt_k": 820} if update is None else update)
    after = complete.compile_files(original(), job, cells)
    return before, after


@pytest.mark.parametrize(
    "job,active", [(j, n) for j, nets in contract.JOBS.items() for n in range(len(nets))]
)
def test_one_active_channel_across_export_templates(job, active):
    old, new = pair(job, active)
    saved = deepcopy((old, new))
    result = changes.inspect(job, old, new, active)
    assert result["passed"] is True and result["status"] == "changed", result
    refs = [f"R{701 + 2 * active}", f"R{702 + 2 * active}"]
    assert result["changes"] == [
        {"ref": refs[0], "field": "series_k", "before_k": 220, "after_k": 1000},
        {"ref": refs[1], "field": "shunt_k", "before_k": 1200, "after_k": 820},
    ]
    assert [f["path"] for f in result["files"]] == sorted((SCH, PCB, BILL, PLAN))
    for row in result["files"]:
        assert row["refs"] == refs
        for state, snapshot in (("before", old), ("after", new)):
            assert sha256(snapshot[row["path"]]).hexdigest() == row[state + "_sha256"]
    assert (old, new) == saved and json.loads(json.dumps(result, allow_nan=False)) == result


@pytest.mark.parametrize(
    "update,refs",
    [
        ({}, []),
        ({"series_k": 1200}, ["R701"]),
        ({"shunt_k": 220}, ["R702"]),
        ({"series_k": 1200, "shunt_k": 220}, ["R701", "R702"]),
    ],
)
def test_no_op_or_only_one_value_and_swapped_same_text(update, refs):
    old, new = pair(update=update)
    result = changes.inspect(CC, old, new, 0)
    assert result["passed"] and [c["ref"] for c in result["changes"]] == refs
    assert result["status"] == ("changed" if refs else "unchanged")
    assert len(result["files"]) == (4 if refs else 0)


def reject(old, new, active=0, job=CC):
    result = changes.inspect(job, old, new, active)
    assert result["passed"] is False and result["status"] == "rejected", result
    assert result["issue"] and not result["files"] and not result["changes"]
    return result["issue"]


@pytest.mark.parametrize("active", [True, False, -1, 2, 0.0, "0", None])
def test_active_is_zero_based_and_strict(active):
    assert reject(*pair(), active) == "active"


def test_only_single_channel_supported_on_pull_and_no_job_swap():
    old, new = pair("PWR05-pull")
    assert reject(old, new, 1, "PWR05-pull") == "active"
    reject(old, new, 0, "CTL01-pull")
    reject(old, new, 0, "unknown")


@pytest.mark.parametrize(
    "update",
    [
        {"series_k": 390},
        {"origin": [66, 85, 0]},
        {"sign": -1},
        {"via": True},
        {"tap": [62, 84]},
        {"bends": [[63, 85]]},
    ],
)
def test_fully_compiled_but_out_of_scope(update):
    old, new = pair(active=1 if "series_k" in update else 0, update=update)
    assert reject(old, new) == "channel_scope"


@pytest.mark.parametrize("path", [SCH, PCB, BILL, PLAN])
def test_dropping_any_one_update_rejects(path):
    old, new = pair()
    new[path] = old[path]
    reject(old, new)


@pytest.mark.parametrize(
    "path,target,replacement",
    [
        (PRO, b"42", b"43"),
        ("COPYING", b"Example", b"changed"),
        ("kit/sym-lib-table", b"KiCad", b"Alias"),
        ("kit/CopperLoop.pretty/R0603.kicad_mod", b"F.Cu", b"B.Cu"),
        (SCH, b'"Value" "220k"', b'"Value" "330k"'),
        (PCB, b'"Value" "220k"', b'"Value" "330k"'),
        (SCH, b'"Value" "1000k"', b'"Value" "820k"'),
        (PCB, b'"Value" "820k"', b'"Value" "1000k"'),
        (PCB, b"(width 0.25)", b"(width 0.35)"),
        (PCB, b"(width 0.2)", b"(width 0.3)"),
        (PCB, b'(net "/PROBE0")', b'(net "/PROBE1")'),
        (SCH, b"R701 and 220k", b"R701 and 1000k"),
        (SCH, b"(wire", b"; added comment\n(wire"),
        (PCB, b"(footprint", b" (footprint"),
        (BILL, b"R701,1000k", b"R701,820k"),
        (BILL, b"TP701,MON1", b"TP701,TEST"),
        (BILL, b"1,yes", b"1,no"),
        (PLAN, b"1000,", b"1500,"),
        (PLAN, b"\n", b"\r\n"),
    ],
)
def test_extra_byte_mutations_are_not_covered_by_legitimate_edits(path, target, replacement):
    old, new = pair()
    assert target in new[path]
    new[path] = new[path].replace(target, replacement, 1)
    reject(old, new)


def test_identical_coordinates_with_different_number_spelling_rejected():
    old, new = pair()
    plan = json.loads(new[PLAN])
    plan["channels"][0]["origin"][0] = float(plan["channels"][0]["origin"][0])
    new[PLAN] = canonical(plan)
    assert reject(old, new) == "channel_scope"


def test_tampered_inputs_cannot_define_their_own_reference():
    old, new = pair()
    for path in (SCH, PCB):
        uuid = contract.uid("symbol" if path == SCH else "footprint", "R701").encode()
        pair_of_fakes = [
            files | {path: files[path].replace(uuid, b"other")} for files in (old, new)
        ]
        reject(*pair_of_fakes)
        identical_bad = old | {
            path: old[path].replace(b'"Reference" "R701"', b'"Reference" "R702"')
        }
        reject(identical_bad, identical_bad)
    # A matching reference printed in a note cannot replace a component change.
    new[PCB] = old[PCB].replace(b"(width 0.25)", b'(width 0.25) (text "1000k")')
    reject(old, new)


def test_missing_or_added_files_invalid_snapshots_and_duplicate_json_fields():
    old, new = pair()
    reject(old, new | {"fixture.json": b"{}"})
    reject(old, new | {"../extra": b"file"})
    reject(old, new | {PCB: "not bytes"})
    reject(old, new | {PLAN: new[PLAN].replace(b"{", b'{"job":"CTL01-cc",', 1)})
    del new["COPYING"]
    reject(old, new)


@pytest.mark.parametrize("filename", ["bad\nname", "\x00key", "/tmp/item", "a//b", "./x", "dir\\x"])
def test_ambiguous_or_non_printable_filenames_on_both_sides(filename):
    old, new = pair()
    assert reject(old | {filename: b"value"}, new | {filename: b"value"}) == "snapshot"


@pytest.mark.parametrize("path", [PRO, "kit/fp-lib-table", "kit/CopperLoop.kicad_sym"])
def test_missing_required_template_support_file_from_both_sides(path):
    old, new = pair()
    for files in (old, new):
        del files[path]
    assert reject(old, new) == "project_scope"


def test_duplicate_project_and_invalid_top_level_forms():
    old, new = pair()
    for files in (old, new):
        files["kit/duplicate.kicad_pcb"] = files[PCB]
        files["kit/duplicate.kicad_sch"] = files[SCH]
        files["kit/duplicate.kicad_pro"] = files[PRO]
    assert reject(old, new) == "project_scope"
    for path in (SCH, PCB):
        old, new = pair()
        new[path] = new[path].rstrip()[:-1]
        assert reject(old, new) == "invalid_export"


@pytest.mark.parametrize(
    "path,old_atom,new_atom",
    [
        (SCH, b'(pin "1" (uuid', b'(pin "3" (uuid'),
        (PCB, b'(net "Net-(J1-CC1)")', b'(net "GND")'),
        (PCB, b'(path "/', b'(path "/other/'),
        (
            SCH,
            b'(property "Reference" "R701"',
            b'(property "Value" "220k")(property "Reference" "R701"',
        ),
        (SCH, b'(lib_id "CopperLoop:R0603")', b'(lib_id "Other:R0603")'),
        (PCB, b'(footprint "CopperLoop:R0603"', b'(footprint "Other:R0603"'),
    ],
)
def test_reject_shared_invalid_bindings_even_with_consistent_bill_and_plan(
    path, old_atom, new_atom
):
    old, new = pair()
    for files in (old, new):
        assert old_atom in files[path]
        files[path] = files[path].replace(old_atom, new_atom, 1)
    reject(old, new)


def test_preserve_old_comment_exactly():
    old, new = pair()
    for files in (old, new):
        files[PCB] = files[PCB].replace(b"(segment ", b"; old note R701=220k\n(segment ", 1)
    assert changes.inspect(CC, old, new, 0)["passed"]
    new[PCB] = new[PCB].replace(b"; old note R701=220k", b"; old note R701=1000k")
    assert reject(old, new) == "pcb_bytes"
