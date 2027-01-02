import json
from hashlib import sha256
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.suite import audit, pack, registry

DATA = Path(__file__).resolve().parents[1] / "docs/evaluation/v20/controls"
IMAGE = "example/verifier:dev"


def test_public_registry_has_bounded_denominators(capsys):
    assert main(["suite", "list", "--json"]) == 0
    data = json.loads(capsys.readouterr().out)
    tasks = data["tasks"]
    assert data["coverage"] == registry.coverage(tasks)
    assert len(tasks) == 23
    assert len({t["participant_sha256"] for t in tasks.values()}) == 23
    assert data["coverage"]["project_variants"] == 9
    assert data["coverage"]["source_projects"] == data["coverage"]["synthetic_brief_families"] == 4
    assert data["coverage"]["holdout_projects"] == 0
    assert tasks["receivers-n01"]["parent"] == "sense-n01"
    assert tasks["design-d05"]["family"] == tasks["assembly-f04"]["family"]
    assert tasks["firmware-w01"]["family"] == tasks["circuit-f02"]["family"]


@pytest.fixture
def transport(tmp_path):
    root = tmp_path / "pack"
    stats = pack.build(tmp_path / "demos", root, IMAGE, track="circuit")
    assert stats["variants"] == 4 and not stats["oracle"]
    return root


def test_common_public_footprint_with_controls(transport, tmp_path):
    private = tmp_path / "control"
    assert (
        main(
            [
                "suite",
                "pack",
                "--track",
                "circuit",
                "--out",
                str(private),
                "--verifier-image",
                IMAGE,
                "--with-oracle",
            ]
        )
        == 0
    )
    for root, oracle in ((transport, False), (private, True)):
        flags = ["--with-oracle"] if oracle else []
        assert (
            main(
                [
                    "suite",
                    "verify",
                    str(root),
                    "--track",
                    "circuit",
                    "--verifier-image",
                    IMAGE,
                    *flags,
                ]
            )
            == 0
        )
        folder = root / "circuit-f01"
        assert (folder / "solution").exists() is oracle
        assert pack.inventory(folder / "environment") == pack.inventory(
            transport / "circuit-f01/environment"
        )
        with pytest.raises(ValueError):
            pack.verify(root, IMAGE, track="circuit", oracle=not oracle)
    (private / "circuit-f01/solution/solve.sh").write_text("exit 0")
    with pytest.raises(ValueError, match="control_sha256"):
        pack.verify(private, IMAGE, track="circuit", oracle=True)
    with pytest.raises(FileExistsError):
        pack.build(tmp_path / "demos", transport, IMAGE, track="circuit")


@pytest.mark.parametrize(
    "fault",
    [
        "leak",
        "hardlink",
        "symlink",
        "permission",
        "self_attest",
        "extra",
        "network",
        "missing",
        "image",
    ],
)
def test_tampered_transports(transport, fault):
    folder = transport / "circuit-f01"
    public = folder / "environment/public"
    script = folder / "tests/test.sh"
    if fault == "leak":
        (public / "solution").write_text("illicit")
    if fault == "hardlink":
        (public / "linked").hardlink_to(script)
    if fault == "symlink":
        (folder / "solution").symlink_to(public)
    if fault == "permission":
        script.chmod(0o644)
    if fault == "self_attest":
        req = public / "requirements.json"
        req.write_bytes(b"{}")
        file = folder / "bundle.json"
        manifest = json.loads(file.read_bytes())
        manifest["public"][req.name] = sha256(req.read_bytes()).hexdigest()
        file.write_text(json.dumps(manifest, indent=2) + "\n")
    if fault == "extra":
        (folder / "extra").mkdir()
    if fault == "network":
        (folder / "environment/docker-compose.yaml").write_text("services: {}")
    if fault == "missing":
        script.unlink()
    if fault == "image":
        (folder / "tests/Dockerfile").write_text("FROM example/verifier:other\n")
    with pytest.raises((OSError, ValueError)):
        pack.verify(transport, IMAGE, track="circuit")


def test_compact_controls_and_labels():
    result = audit.check(DATA)
    assert result["trials"] == 46 and result["models"] == 0
    assert result["counts"]["pass"] == 23
    assert result["measurements"] == 4133 and result["controller_ticks"] == 6400
    rows = audit.read(DATA / "trials.json")
    with pytest.raises(ValueError):
        audit.summarize(rows[:-1])
    for field, value in [
        ("passed", True),
        ("status", "pass"),
        ("arm", "oracle"),
        ("task_checksum", "0" * 64),
        ("task_digest", "sha256:" + "0" * 64),
        ("total_ms", -1),
        ("grade_sha256", "f" * 64),
    ]:
        with pytest.raises(ValueError):
            audit.summarize([rows[0] | {field: value}, *rows[1:]])
