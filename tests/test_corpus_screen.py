import json
from hashlib import sha256
from pathlib import Path

import pytest
from sexpdata import loads

from copperloop.cli import main
from copperloop.corpus import overlap, screen


def test_translated_anchors_reversed_tracks_and_renames():
    def pcb(x, y):
        return loads(f'(board (footprint "x" (at {x} {y})) (segment (start {x} {y}) (end 3 4)))')

    base = screen.fingerprint(pcb(1, 2))
    alternate = loads(
        '(board (segment (start 13.5 14) (end 11.5 12) (net "q")) (footprint "y" (at 11.5 12)))'
    )
    assert base == screen.fingerprint(alternate)
    assert base != screen.fingerprint(pcb(2, 2))
    assert screen.fingerprint(loads("(board)")) is None


def test_group_is_transitive_and_does_not_join_unknowns():
    rows = [
        dict(board="a", family="1", hashes={}),
        dict(board="b", family="2", hashes={".kicad_pcb": "ab"}),
        dict(board="c", family="3", hashes={}, geometry="zz"),
        dict(board="d", family="1", hashes={".kicad_pcb": "ab"}, geometry="zz"),
        dict(board="e", family="5", hashes={}),
        dict(board="f", family="6", hashes={}),
    ]
    assert screen.groups(rows) == screen.groups(rows[::-1]) == [["a", "b", "c", "d"], ["e"], ["f"]]


def create(folder, name="a"):
    folder.mkdir(exist_ok=True)
    pcb = folder / f"{name}.kicad_pcb"
    pcb.write_bytes(b"(kicad_pcb (version 20260624))")
    pcb.with_suffix(".kicad_pro").write_bytes(b"{}")
    return pcb


def test_sidecars_copied_to_temp_and_sources_preserved(tmp_path, monkeypatch):
    pcb = create(tmp_path, "--option")
    dru = pcb.with_suffix(".kicad_dru")
    dru.write_bytes(b"foobar")
    original = pcb.read_bytes()

    def native(path, info):
        assert path != pcb and not path.name.startswith("-")
        assert path.with_suffix(".kicad_dru").read_bytes() == b"foobar"
        assert path.with_suffix(".kicad_pro").read_bytes() == b"{}"
        path.write_bytes(b"changed")
        return "candidate"

    monkeypatch.setattr(screen, "_measure", native)
    row = screen.screen_one(tmp_path, pcb)
    assert row["status"] == "candidate" and row["format"] == 20260624
    assert pcb.read_bytes() == original
    assert row["hashes"][".kicad_dru"] == sha256(b"foobar").hexdigest()


def test_missing_linked_and_large_sources_are_not_executed(tmp_path, monkeypatch):
    pcb = create(tmp_path)
    monkeypatch.setattr(screen, "_measure", lambda *_: pytest.fail())
    project = pcb.with_suffix(".kicad_pro")
    project.unlink()
    assert screen.screen_one(tmp_path, pcb)["status"] == "missing_project"
    project.symlink_to(pcb)
    assert screen.screen_one(tmp_path, pcb)["status"] == "symlink"
    project.unlink()
    project.write_bytes(b"{}")
    monkeypatch.setattr(screen, "LIMIT", 3)
    row = screen.screen_one(tmp_path, pcb)
    assert row["status"] == "size_limit"
    assert row["hashes"][".kicad_pcb"] == sha256(pcb.read_bytes()).hexdigest()


def test_screen_cli_guard_and_failed_records(tmp_path, monkeypatch):
    folder = tmp_path / "in"
    create(folder, "a")
    create(folder, "b")
    out = tmp_path / "screen.json"

    def run(output):
        return main(["eval", "screen", str(folder), "--out", str(output)])

    assert run(folder / "report.json") == 2
    monkeypatch.setattr(screen, "kicad_version", lambda: "10.0.80")
    assert run(out) == 2 and not out.exists()
    monkeypatch.setattr(screen, "kicad_version", lambda: "10.0.8")

    def trial(path, info):
        if info["family"] == "a":
            raise RuntimeError("KiCad timed out")
        raise RuntimeError("KiCad exited 3: private error text")

    monkeypatch.setattr(screen, "_measure", trial)
    assert run(out) == 1
    assert json.loads(out.read_text())["counts"] == {"timeout": 1, "cli_error": 1}
    assert "private" not in out.read_text()
    assert run(out) == 2
    assert main(["eval", "overlap", str(out), str(out), "--out", str(tmp_path / "diff")]) == 1


def inventory(family, digest, geometry):
    path = f"{family}/x.kicad_pcb"
    row = dict(
        board=path,
        family=family,
        hashes={".kicad_pcb": digest * 64},
        geometry=geometry and geometry * 64,
        status="candidate",
    )
    return json.dumps(
        dict(protocol=screen.PROTOCOL, rows=[row], groups=[[path]], counts=dict(candidate=1))
    ).encode()


@pytest.mark.parametrize(
    ("other", "verdict"),
    [
        (("TEST", "2", "a"), "overlap"),
        (("different", "1", "a"), "overlap"),
        (("different", "2", "b"), "overlap"),
        (("different", "2", None), "incomplete"),
        (("different", "2", "a"), "no_known_match"),
    ],
)
def test_overlap_evidence_and_uncertainty(other, verdict):
    source = inventory("test", "1", "b")
    result = overlap.compare(source, inventory(*other))
    assert result["verdict"] == verdict
    assert result["screen_sha256"][0] == sha256(source).hexdigest()


@pytest.mark.parametrize(
    ("key", "value"), [("counts", {}), ("groups", []), ("rows", [{}]), ("protocol", "next")]
)
def test_inconsistent_inventory(key, value):
    source = inventory("test", "1", "b")
    with pytest.raises(ValueError):
        overlap.compare(source, json.dumps({**json.loads(source), key: value}).encode())


def test_native_fixture_has_no_reference(tmp_path):
    import shutil

    if not shutil.which("kicad-cli"):
        pytest.skip("requires KiCad")
    pcb = create(tmp_path)
    pcb.write_bytes((Path(__file__).parents[1] / "src/copperloop/bridge.kicad_pcb").read_bytes())
    row = screen.screen_one(tmp_path, pcb)
    assert row["geometry"] and row["status"] == "no_reference"
    assert row["errors"] == row["opens"] == 0
