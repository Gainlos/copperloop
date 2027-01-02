import json
import tomllib
from hashlib import sha256
from pathlib import Path

import pytest

from copperloop import harbor
from copperloop.cli import main


@pytest.mark.parametrize("track", ["circuit", "assembly"])
def test_separate_harbor_artifact_paths(tmp_path, track):
    out = tmp_path / track
    assert main(["harbor", track, "F02", "--out", str(out)]) == 0
    contract = tomllib.loads((out / "task.toml").read_text())
    manifest = json.loads((out / "bundle.json").read_bytes())
    assert contract["verifier"]["environment_mode"] == "separate"
    assert (
        contract["artifacts"]
        == manifest["artifacts"]
        == ["/work/" + name for name in harbor.INPUTS[track]]
    )
    assert not (out / "solution").exists()
    public = out / "environment/public"
    assert manifest["public"] == {
        p.relative_to(public).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in public.rglob("*")
        if p.is_file()
    }
    assert "COPY public/ /work/" in (out / "environment/Dockerfile").read_text()
    for ctx in ("environment", "tests"):
        assert "network_mode: none" in (out / ctx / "docker-compose.yaml").read_text()
    assert main(["harbor", track, "F02", "--out", str(out)]) == 2
    private = tmp_path / "private"
    harbor.bundle(track, "F02", Path("."), "test:abc", private, oracle=True)
    assert (private / "solution/solve.sh").exists()
    assert json.loads((private / "bundle.json").read_bytes())["public"] == manifest["public"]
    assert set(x.name for x in (private / "solution").iterdir()) == {
        "solve.sh",
        *harbor.INPUTS[track],
    }
    script = (private / "tests/test.sh").read_text()
    assert '*) exit "$rc"' in script and f"copperloop {track} grade F02" in script


def test_sense_bundle_is_local_and_keeps_solution_private(tmp_path, monkeypatch):
    def public(task, root, folder):
        folder.mkdir(parents=True)
        (folder / "instruction.md").write_text(task.brief)
        (folder / "changes.json").write_text("{}")

    monkeypatch.setattr(harbor.sense, "export", public)
    out = tmp_path / "task"
    harbor.bundle("sense", "N02", tmp_path, "test:abc", out, oracle=True)
    assert (out / "environment/public/changes.json").read_text() == "{}"
    assert set(json.loads((out / "solution/changes.json").read_text())) == {"R1", "R2", "C2"}
    assert "/work/changes.json" in (out / "tests/test.sh").read_text()


@pytest.mark.parametrize(
    "tag", ["test", "test:latest\nUSER root", "bad image:1", "--image", "repo@sha256:12"]
)
def test_no_untrusted_dockerfile_content(tmp_path, tag):
    with pytest.raises(ValueError):
        harbor.bundle("circuit", "F02", tmp_path, tag, tmp_path / "a")
    with pytest.raises(ValueError):
        harbor.bundle("sense", "F02", tmp_path, "test:ok", tmp_path / "b")


@pytest.mark.parametrize(
    ("track", "key", "file"),
    [("design", "D02", "design.json"), ("receivers", "N04", "changes.json")],
)
def test_bounded_public_design_and_board_artifacts(track, key, file, tmp_path, monkeypatch):
    def export(task, root, folder):
        folder.mkdir(parents=True)
        (folder / "instruction.md").write_text(task.circuit.brief)
        (folder / "changes.json").write_text("{}")

    monkeypatch.setattr(harbor.receivers, "export", export)
    out = tmp_path / "case"
    harbor.bundle(track, key, tmp_path, "test:dev", out, oracle=True)
    spec = tomllib.loads((out / "task.toml").read_text())
    assert spec["artifacts"] == ["/work/" + file]
    assert f"copperloop {track} grade {key} /work/{file}" in (out / "tests/test.sh").read_text()
    assert not any(json.loads((out / "environment/public" / file).read_bytes()).values())
    assert json.loads((out / "solution" / file).read_bytes())
    assert not (out / "environment/public/solution").exists()
