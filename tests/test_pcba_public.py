"""Offline public-calibration contracts. No Docker, benchmark ZIP or account required."""

import io
import json
import stat
import tarfile
import zipfile
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
EVIDENCE = ROOT / "docs/evaluation/external"


@pytest.fixture
def pcba(monkeypatch, tmp_path):
    monkeypatch.syspath_prepend(str(ROOT))
    from ci import pcba_public

    monkeypatch.setattr(pcba_public, "CACHE", tmp_path)
    return pcba_public


@pytest.fixture
def controls(pcba):
    from ci import pcba_public_controls

    return pcba_public_controls


@pytest.fixture
def snapshot():
    inventory = json.loads((EVIDENCE / "inventory.json").read_bytes())
    rows = inventory["archives"]
    manifest = "file,bytes,sha256\r\n" + "".join(
        f"{row['file']},{row['bytes']},{row['sha256']}\r\n" for row in rows
    )
    meta = {
        "id": inventory["dataset"],
        "sha": inventory["revision"],
        "siblings": [
            {
                "rfilename": r["file"],
                "size": r["bytes"],
                "lfs": {"size": r["bytes"], "sha256": r["sha256"]},
            }
            for r in rows
        ],
    }
    return manifest.encode(), meta


def test_public_manifest_matches_pinned_hash_and_metadata(pcba, snapshot):
    manifest, meta = snapshot
    rows = pcba.manifest_rows(manifest, meta)
    assert len(rows) == 10
    assert {Path(r["file"]).stem for r in rows} >= set(pcba.PILOTS)
    with pytest.raises(ValueError, match="hash"):
        pcba.manifest_rows(manifest + b"\r\n", meta)
    with pytest.raises(ValueError, match="revision"):
        pcba.manifest_rows(manifest, meta | {"sha": "main"})
    meta["siblings"][0]["lfs"]["sha256"] = "f" * 64
    with pytest.raises(ValueError, match="disagree"):
        pcba.manifest_rows(manifest, meta)


def test_cache_is_offline_by_default_and_never_replaces_a_bad_zip(pcba, snapshot, monkeypatch):
    monkeypatch.setattr(pcba.urllib.request, "urlopen", lambda *a, **k: pytest.fail("network"))
    with pytest.raises(ValueError, match="--fetch"):
        pcba.inventory()
    row = pcba.manifest_rows(*snapshot)[0]
    path = pcba.CACHE / row["file"]
    path.parent.mkdir()
    path.write_bytes(b"corrupt")
    with pytest.raises(ValueError, match="hash"):
        pcba.task_bytes(row, fetch=True)
    assert path.read_bytes() == b"corrupt"
    path.unlink()
    path.symlink_to("missing")
    with pytest.raises(ValueError, match="symlink"):
        pcba.task_bytes(row, fetch=True)


def archive(pcba, *, extra=None, role="separate", network="no-network"):
    task = pcba.PILOTS[0]
    buffer = io.BytesIO()
    with zipfile.ZipFile(buffer, mode="w") as out:
        out.writestr(
            f"{task}/task.toml",
            f"""
schema_version = "1.4"
artifacts = ["/app/submission"]
[agent]
user = "65532:65532"
timeout_sec = 60
[verifier]
user = "65532:65532"
environment_mode = "{role}"
timeout_sec = 60
[environment]
network_mode = "no-network"
cpus = 2
memory_mb = 4096
storage_mb = 4096
build_timeout_sec = 30
[[steps]]
name = "example"
[steps.agent]
network_mode = "{network}"
""",
        )
        out.writestr(f"{task}/environment/Dockerfile", f"FROM {pcba.IMAGES[0]}\n")
        for name in ("instruction.md", "tests/test.sh", "solution/solve.sh"):
            out.writestr(f"{task}/{name}", "fake")
        if extra:
            out.writestr(extra, "unexpected")
    return zipfile.ZipFile(buffer)


def test_role_separation_and_directories(pcba, controls):
    task = pcba.PILOTS[0]
    with archive(pcba) as z:
        pcba.check_entries(z, task)
        assert pcba.task_details(z, task)["steps"] == ["example"]
        assert list(controls.stage(z, task, "environment")) == ["Dockerfile"]
        assert list(controls.stage(z, task, "solution")) == ["solution/solve.sh"]
        assert list(controls.stage(z, task, "tests")) == ["tests/test.sh"]
        with pytest.raises(ValueError, match="phase"):
            controls.stage(z, task, "agent")
    with archive(pcba, network="public") as z, pytest.raises(ValueError, match="network"):
        pcba.task_details(z, task)
    with archive(pcba, role="shared") as z, pytest.raises(ValueError, match="isolated"):
        pcba.task_details(z, task)


@pytest.mark.parametrize(
    "suffix", ["../other", "/abs", r"tests\other", "TASK.TOML", "task.toml/sub", "tests"]
)
def test_reject_archive_path_escape_aliases_and_collisions(pcba, suffix):
    task = pcba.PILOTS[0]
    with archive(pcba, extra=f"{task}/{suffix}") as z, pytest.raises(ValueError, match="path"):
        pcba.check_entries(z, task)


def test_reject_zip_symlink(pcba):
    task = pcba.PILOTS[0]
    link = zipfile.ZipInfo(f"{task}/link")
    link.external_attr = (stat.S_IFLNK | 0o777) << 16
    with archive(pcba, extra=link) as z, pytest.raises(ValueError, match="regular"):
        pcba.check_entries(z, task)


def test_intercontainer_handoff_only_carries_regular_submission_files(controls):
    assert controls.submission(controls.bundle({"./test.txt": (b"sample", 0o6777)})) == {
        "app/submission/test.txt": (b"sample", 0o755)
    }
    for path in ("./../../tests/test.sh", "/app/submission/file", "../link", "./a/../b"):
        with pytest.raises(ValueError, match="path"):
            controls.submission(controls.bundle({path: (b"", 0o644)}))
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as tar:
        link = tarfile.TarInfo("link")
        link.type, link.linkname = tarfile.SYMTYPE, "/secret"
        tar.addfile(link)
    with pytest.raises(ValueError, match="member"):
        controls.submission(data.getvalue())


def test_no_host_mounts_privileges_or_network(controls):
    for role in ("solution", "tests", "probe"):
        flags = controls.run_flags(
            role,
            {"memory_mb": 3968, "cpus": 2, "artifacts": ["/app/submission"], "sandbox_markers": []},
        )
        assert set(flags) >= {
            "--network=none",
            "--read-only",
            "--pull=never",
            "65532:65532",
            "--cap-drop=ALL",
            "--pids-limit=256",
            "--security-opt=no-new-privileges:true",
            "--cpus",
            "--memory",
            "3968m",
        }
        assert not set(flags) & {
            "--mount",
            "-v",
            "--volume",
            "--privileged",
            "--env-file",
            "--device",
        }
        assert any(f.startswith("/solution:") for f in flags) == (role == "solution")
        assert any(f.startswith("/tests:") for f in flags) == (role == "tests")


def test_scores_are_strict_and_never_imputed(controls):
    assert controls.parse_reward(b"[1.0, 1]") == 1
    assert controls.parse_reward(b"[0, 0]") == 0
    assert controls.parse_reward(b"[0.29, 0.29]") == 0.29
    for invalid in (b"", b"[0,1]", b"[1.1,1.1]", b"[true,true]", b"[null,0]", b"[NaN,NaN]"):
        with pytest.raises(ValueError):
            controls.parse_reward(invalid)


def test_cache_rejects_path_traversal_before_fetch(pcba, monkeypatch):
    monkeypatch.setattr(pcba.urllib.request, "urlopen", lambda *a, **k: pytest.fail("network"))
    for name in ("/tmp/task.zip", "../task.zip", "tasks/../task.zip", "tasks\\task.zip"):
        with pytest.raises(ValueError, match="cache path"):
            pcba.snapshot_file(name, "example", 1024, fetch=True)


def test_distinct_handoff_target_and_cannot_replace_grader(controls):
    data = controls.bundle({"./file": (b"sample", 0o600)})
    assert controls.submission(data, "/app/output") == {"app/output/file": (b"sample", 0o600)}
    with pytest.raises(ValueError, match="handoff target"):
        controls.submission(data, "/tests")
    with pytest.raises(ValueError, match="artifact path"):
        controls.run_flags("tests", {"artifacts": ["/"]})
    conflict = controls.bundle({"./x": (b"", 0o600), "./x/file": (b"sample", 0o600)})
    with pytest.raises(ValueError, match="colliding"):
        controls.submission(conflict)


def test_ten_tasks_partitioned_and_locked(pcba, controls):
    records = json.loads((EVIDENCE / "inventory.json").read_bytes())["archives"]
    contracts = {Path(r["file"]).stem: r["contract"] for r in records}
    assert set(contracts) == set(pcba.PILOTS) | set(controls.EXTENSION)
    assert not set(pcba.PILOTS) & set(controls.EXTENSION)
    assert {c["base"] for c in contracts.values()} == set(pcba.IMAGES)
    assert all(
        c["network"] == "no-network" and c["verifier_mode"] == "separate"
        for c in contracts.values()
    )
    assert contracts["rf-dock-v0.1-design"]["artifacts"] == ["/app/output"]
    assert [name for name, c in contracts.items() if "landlock" in c["sandbox_markers"]] == [
        pcba.PILOTS[0]
    ]


def test_timeout_cleanly_removes_only_the_named_control(controls, tmp_path, monkeypatch):
    monkeypatch.setattr(controls.subprocess, "check_output", lambda *a, **k: "unix:///example")
    docker = controls.Docker(tmp_path)
    invoked = []

    def timeout_or_cleanup(command, **options):
        invoked.append(command)
        assert set(options["env"]) == {"PATH", "HOME", "DOCKER_BUILDKIT"}
        assert options["cwd"] == tmp_path.resolve()
        if "run" in command:
            raise controls.subprocess.TimeoutExpired(command, options["timeout"])

    monkeypatch.setattr(controls.subprocess, "run", timeout_or_cleanup)
    pilot = {
        "cpus": 2,
        "memory_mb": 4096,
        "verifier_seconds": 30,
        "artifacts": ["/app/submission"],
        "sandbox_markers": [],
    }
    with pytest.raises(controls.subprocess.TimeoutExpired):
        docker.run("image", pilot, "tests", b"sample")
    run, cleanup = invoked
    name = run[run.index("--name") + 1]
    assert name.startswith("pcba-control-")
    assert cleanup == [*docker.prefix, "rm", "-f", name]


def test_reject_remote_daemon_and_redact_errors(controls, tmp_path, monkeypatch):
    monkeypatch.setattr(controls.subprocess, "check_output", lambda *a, **k: "ssh://remote")
    with pytest.raises(ValueError, match="local"):
        controls.Docker(tmp_path)
    monkeypatch.setattr(controls.subprocess, "check_output", lambda *a, **k: "unix:///example")
    docker = controls.Docker(tmp_path)
    monkeypatch.setattr(
        controls.subprocess,
        "run",
        lambda *a, **k: controls.subprocess.CompletedProcess(
            [], 1, stdout=b"untrusted output", stderr=b"private path: permission denied"
        ),
    )
    with pytest.raises(RuntimeError) as error:
        docker.invoke("run", "--rm")
    assert str(error.value) == "docker run exited 1 (permission denied)"


def check_receipt(pcba, name, ordered_tasks):
    report = json.loads((EVIDENCE / name).read_bytes())
    rows = {
        Path(row["file"]).stem: row
        for row in json.loads((EVIDENCE / "inventory.json").read_bytes())["archives"]
    }
    assert report["dataset"] == pcba.DATASET and report["revision"] == pcba.REVISION
    assert report["manifest_sha256"] == pcba.MANIFEST
    assert report["mode"] == "docker-final-stage"
    assert report["runtime_user"] == pcba.USER
    assert [r["task"] for r in report["results"]] == list(ordered_tasks)
    scores = []
    for record in report["results"]:
        row = rows[record["task"]]
        assert record["zip_sha256"] == row["sha256"]
        assert record["base"] == row["contract"]["base"]
        assert record["tools"]["kicad-cli"] == "9.0.8"
        assert [r["arm"] for r in record["runs"]] == ["noop", "reference"]
        for expected, trial in enumerate(record["runs"]):
            assert trial["expected"] == expected
            assert trial["matched"] == (trial["reward"] == expected)
            assert (trial["reward"] is None) == ("error" in trial)
            assert trial["seconds"] > 0
        scores.append(tuple(r["reward"] for r in record["runs"]))
    return scores


def test_frozen_first_three_include_unscored_and_setup_failures(pcba):
    assert check_receipt(pcba, "first-three.json", pcba.PILOTS) == [(0, 0.29), (0, 1), (0, None)]
    assert check_receipt(pcba, "ht-fer-setup.json", pcba.PILOTS[:1]) == [(0, None)]


def test_frozen_extension_keeps_partial_scores_and_unscored_rows(pcba, controls):
    scores = check_receipt(pcba, "additional-seven.json", controls.EXTENSION)
    assert scores == [(0, 0.15), (None, None), (0, None), (0, 1), (0, 1), (0, None), (None, None)]
    all_scores = check_receipt(pcba, "first-three.json", pcba.PILOTS) + scores
    assert sum(pair == (0, 1) for pair in all_scores) == 3
    assert sum(score is None for pair in all_scores for score in pair) == 7
    assert sum(score == index for pair in all_scores for index, score in enumerate(pair)) == 11


def test_runtime_probe_is_tied_to_the_audited_image():
    first = json.loads((EVIDENCE / "first-three.json").read_bytes())
    evidence = json.loads((EVIDENCE / "runtime.json").read_bytes())
    runtime = evidence["inside"]
    assert evidence["image"] == first["results"][-1]["image"]
    assert runtime["uid"] == runtime["gid"] == 65532
    assert runtime["landlock_errno"] == 38 and runtime["landlock_abi"] is None
    assert runtime["temporary_flags"]["ST_NOEXEC"]
    assert runtime["process"]["NoNewPrivs"] == "1"
    assert evidence["docker"]["NetworkMode"] == "none"
    assert evidence["docker"]["ReadonlyRootfs"] and not evidence["docker"]["Privileged"]


def test_diagnostics_separate_from_formal_denominators(pcba, controls):
    tasks = [pcba.PILOTS[0], controls.EXTENSION[0], controls.EXTENSION[1], pcba.PILOTS[2]]
    assert check_receipt(pcba, "diagnostics.json", tasks) == [
        (0, 0.29),
        (0, 0.15),
        (None, None),
        (0, None),
    ]
    report = json.loads((EVIDENCE / "diagnostics.json").read_bytes())
    assert report["purpose"] == "diagnostic-only"
    ht, pf, rf, ac = [r["runs"][1] for r in report["results"]]
    assert "build policy could not be installed" in ht["diagnostic_markers"]
    assert "function not implemented" in ht["diagnostic_markers"]
    assert "no parseable native" in pf["diagnostic_markers"]
    assert "failed to map segment" in rf["error"]
    assert "infrastructure_error" in ac["error"]
