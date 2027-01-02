"""Test the predeclared engineering gates without touching third-party project bytes."""

from copy import deepcopy
from pathlib import Path
from xml.etree import ElementTree as ET

import pytest
from sexpdata import loads

from copperloop.blind.workorder import parse
from copperloop.intake import cohort, screen

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v38"


def test_connectivity_by_pin_sets():
    xml = ET.fromstring("""<export><components>
      <comp ref="R1"><value>1k</value><footprint>L:R</footprint></comp>
      <comp ref="R2"><value>2k</value><footprint>L:R</footprint></comp>
    </components><nets><net code="1" name="output">
      <node ref="R1" pin="2"/><node ref="R2" pin="1"/>
    </net></nets></export>""")
    board = """(kicad_pcb
      (footprint "L:R" (property "Reference" "R2") (property "Value" "2k") (pad "1" (net "renamed")))
      (footprint "L:R" (property "Reference" "R1") (property "Value" "1k") (pad "2" (net "renamed")))
      (footprint "mechanical" (property "Reference" "MH1")))"""
    result = screen.circuit(xml, loads(board))
    assert result["circuit_sha256"] == result["layout_sha256"]
    assert (result["linked"], result["nets"]) == (2, 1)
    swapped = screen.circuit(xml, loads(board.replace('pad "2"', 'pad "1"')))
    assert swapped["differences"] == 2
    changed = screen.circuit(xml, loads(board.replace("2k", "1k")))
    assert changed["changed"] == 1
    with pytest.raises(ValueError, match="ambiguous"):
        screen.circuit(xml, loads(board.replace("R2", "R1")))


def test_reports_exclusions_and_active_warnings():
    issue = dict(type="marker", severity="error", excluded=True)
    finding = dict(type="link", severity="warning")
    results = screen.evidence(
        {"sheets": [dict(violations=[finding])]},
        dict(violations=[issue], unconnected_items=[], schematic_parity=[finding]),
    )
    record = dict(
        violations=results, structure=dict(linked=5, nets=3, changed=0, unmatched=0, differences=0)
    )
    assert screen.blockers(record) == ["drc", "parity"]
    assert results["drc"]["excluded_error"] == 1
    assert screen.blockers({"issue": "version"}) == ["unresolved"]
    with pytest.raises(ValueError):
        screen.bins([dict(issue, excluded="yes")])
    with pytest.raises(ValueError):
        screen.evidence({"sheets": []}, dict())


def test_archive_and_different_replays():
    report = cohort.verify(ROOT)
    assert len(report["records"]) == 9 and not report["admitted_tasks"]
    assert set(report["counts"]) == {"dev", "holdout", "reserve"}
    data = parse((ROOT / "measurements-1.json").read_bytes())
    other = deepcopy(data)
    other["rows"][0]["saved_sha256"] = "0" * 64
    result = cohort.aggregate(ROOT, data, other)
    assert result["records"][0]["status"] == "unresolved"
    assert "replay" in result["records"][0]["blockers"]
    other["rows"][0]["filename"] = "unexpected"
    with pytest.raises(ValueError, match="screen_fields"):
        cohort.aggregate(ROOT, data, other)


def test_shared_circuit_is_not_counted_twice():
    data = parse((ROOT / "measurements-1.json").read_bytes())
    rows = data["rows"]
    for name in ("structure", "violations"):
        rows[0][name] = deepcopy(rows[1][name])
    result = cohort.aggregate(ROOT, data, data)
    assert all("duplicate" in r["blockers"] for r in result["records"][:2])
    with pytest.raises(ValueError, match="screen_identity"):
        cohort.aggregate(ROOT, data, data | dict(rows=list(reversed(rows))))


def test_corruption_blocks_audit():
    data = parse((ROOT / "measurements-1.json").read_bytes())
    entry = cohort.metadata(ROOT)[0][0]
    row = data["rows"][0]
    with pytest.raises(ValueError, match="diagnostics"):
        cohort.validate(entry, row | dict(violations=row["violations"] | dict(drc={})))
    changed = row["structure"] | dict(unmatched=999)
    with pytest.raises(ValueError, match="structure"):
        cohort.validate(entry, row | dict(structure=changed))


def test_variation_is_diagnostic_only():
    from copperloop.intake import variation

    a = b'(kicad_pcb (footprint "F" (uuid a) (at 8 9)))'
    b = a.replace(b"uuid a", b"uuid b")
    report = variation.contrast(a, b)
    assert not report["parsed_identical"] and report["ignoring_uuids_identical"]
    assert not variation.contrast(a, b.replace(b"8 9", b"9 9"))["ignoring_uuids_identical"]
    assert not variation.contrast(a, b.replace(b'"F"', b'"G"'))["ignoring_uuids_identical"]
    with pytest.raises(ValueError, match="holdout"):
        variation.produce(None, dict(split="holdout"), None)
    evidence = parse((ROOT / "variation.json").read_bytes())
    assert evidence["effect"] == "none"
    assert evidence["runner"] == cohort.digest(
        (ROOT.parents[2] / "ci/intake_variation.py").read_bytes()
    )
    assert evidence["code"] == cohort.digest(Path(variation.__file__).read_bytes())
    assert [r["id"] for r in evidence["rows"]] == [
        r["id"]
        for r in cohort.verify(ROOT)["records"]
        if not r["repeat"] and r["split"] != "holdout"
    ]


def test_native_screen_on_development_project(tmp_path):
    import shutil
    from hashlib import sha1

    from copperloop.board import kicad
    from copperloop.expansion import runner

    if not shutil.which("kicad-cli") or kicad("version", cwd=tmp_path) != "10.0.8":
        pytest.skip("requires KiCad 10.0.8")
    runner.export(tmp_path / "export")
    root = tmp_path / "export/project"
    artifacts = []
    for path in root.rglob("*"):
        if path.is_file():
            data = path.read_bytes()
            artifacts.append(
                dict(
                    path=path.relative_to(root).as_posix(),
                    bytes=len(data),
                    git_blob_sha1=sha1(
                        f"blob {len(data)}\0".encode() + data, usedforsecurity=False
                    ).hexdigest(),
                    sha256=cohort.digest(data),
                )
            )
    candidate = dict(
        id="fixture",
        pcb="submission.kicad_pcb",
        schematic="submission.kicad_sch",
        project="submission.kicad_pro",
    )
    first = screen.scan(candidate, dict(files=artifacts), root)
    cohort.validate(candidate, first)
    assert not screen.blockers(first)
    assert first["structure"]["linked"] == 6
    (root / "submission.kicad_pcb").write_text("wrong")
    assert screen.scan(candidate, dict(files=artifacts), root)["issue"] == "sources"
