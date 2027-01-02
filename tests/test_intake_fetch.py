"""Synthetic bytes only. The checked-in release catalog is tested without a network."""

import hashlib
import json
import os
from unittest.mock import Mock

import pytest

from copperloop.intake import fetch

DATA = b"test file"
SHA = hashlib.sha256(DATA).hexdigest()
GIT = hashlib.sha1(b"blob 9\0" + DATA, usedforsecurity=False).hexdigest()


def test_frozen_sources_have_complete_coverage():
    rows = fetch.read_manifest()
    lock = fetch.read_lock()
    assert [r["id"] for r in rows] == [
        "LED01",
        "LED02",
        "PWR01",
        "PWR02",
        "SNS01",
        "SNS02",
        "LED03",
        "PWR03",
        "SNS03",
    ]
    assert [r["split"] for r in rows] == ["dev", "holdout"] * 3 + ["reserve"] * 3
    assert sum(len(s["files"]) for s in lock["sources"]) == 79
    for row, source in zip(rows, lock["sources"], strict=True):
        paths = {f["path"] for f in source["files"]}
        assert {row["license_path"], row["pcb"], row["project"], row["schematic"]} <= paths
        assert set(row["extra_schematics"]) <= paths
        assert all(
            len(f["git_blob_sha1"]) == 40 and len(f["sha256"]) == 64 for f in source["files"]
        )


@pytest.fixture
def sample(tmp_path, monkeypatch):
    folder = tmp_path.resolve()
    manifest, lock = folder / "sources.json", folder / "source-lock.json"
    row = fetch.read_manifest()[4]  # Includes spaces, a nested folder and two license files.
    row["bytes"] = dict.fromkeys(row["bytes"], len(DATA))
    manifest.write_text(json.dumps({"candidates": [row], "reserves": []}))
    digest = hashlib.sha256(manifest.read_bytes()).hexdigest()
    monkeypatch.setattr(fetch, "MANIFEST_SHA256", digest)
    files = [dict(path=p, bytes=len(DATA), git_blob_sha1=GIT, sha256=SHA) for p in row["bytes"]]
    source = dict(id=row["id"], repo=row["repo"], commit=row["commit"], files=files)
    lock.write_text(
        json.dumps(
            dict(schema="copperloop.source-lock.v1", manifest_sha256=digest, sources=[source])
        )
    )
    monkeypatch.setattr(fetch, "LOCK_SHA256", hashlib.sha256(lock.read_bytes()).hexdigest())
    monkeypatch.setattr(fetch, "_download", Mock(return_value=DATA))
    return manifest, folder / "cache", lock


def test_missing_cache_only_fetched_with_explicit_opt_in(sample):
    _, cache, lock = sample
    with pytest.raises(ValueError, match="FileNotFoundError"):
        fetch.fetch_sources(*sample)
    assert not cache.exists()
    fetch._download.assert_not_called()
    expected = json.loads(lock.read_bytes())
    assert fetch.fetch_sources(*sample, offline=False) == expected
    source = expected["sources"][0]
    assert fetch._download.call_count == len(source["files"])
    prefix = f"https://raw.githubusercontent.com/{source['repo']}/{source['commit']}/"
    assert all(c.args[0].startswith(prefix) for c in fetch._download.call_args_list)
    assert "Kicad%20Files/" in fetch._download.call_args_list[0].args[0]
    fetch._download.reset_mock()
    assert fetch.fetch_sources(*sample) == expected
    fetch._download.assert_not_called()
    (cache / "SNS01" / "LICENSE").unlink()
    with pytest.raises(ValueError, match="LICENSE"):
        fetch.fetch_sources(*sample)
    assert fetch.fetch_sources(*sample, offline=False) == expected
    fetch._download.assert_called_once_with(prefix + "LICENSE", len(DATA))


@pytest.mark.parametrize("target", [0, 2])
def test_manifest_and_lock_are_independently_pinned(sample, target):
    sample[target].write_bytes(sample[target].read_bytes() + b" ")
    with pytest.raises(ValueError, match="changed source metadata"):
        fetch.fetch_sources(*sample, offline=False)
    fetch._download.assert_not_called()


@pytest.mark.parametrize(
    "field,value",
    [
        ("repo", "github.com@other/repo"),
        ("commit", "main"),
        ("id", "../PWR01"),
        ("pcb_url", "https://other.example/board"),
        ("license_url", "file:///anything"),
    ],
)
def test_malformed_upstream_metadata(field, value):
    with pytest.raises(ValueError):
        fetch._validate(fetch.read_manifest()[0] | {field: value})


@pytest.mark.parametrize(
    "path",
    [
        "/absolute",
        "../x",
        "a//b",
        "a/./b",
        "a%2fb",
        "a\\b",
        "a#b",
        "x:y",
        "file.",
        "file ",
        "LICENSE",
        "LiCenSe",
        "license/nested",
        "Library",
        "library/more",
    ],
)
def test_no_traversal_or_aliases(path):
    row = fetch.read_manifest()[0]
    row["auxiliary_paths_bytes"][path] = 123
    with pytest.raises(ValueError):
        fetch._validate(row)


@pytest.mark.parametrize("which", ["root", "directory", "file", "hardlink", "extra"])
def test_cache_cannot_redirect_or_hide_unlisted_inputs(sample, which):
    _, root, _ = sample
    outside = root.parent / "outside"
    outside.mkdir()
    directory = root / "SNS01"
    if which == "root":
        root.symlink_to(outside)
    elif which == "directory":
        directory.mkdir(parents=True)
        (directory / "Kicad Files").symlink_to(outside)
    else:
        fetch.fetch_sources(*sample, offline=False)
        target = directory / "LICENSE"
        if which == "file":
            target.unlink()
            target.symlink_to(outside / "missing")
        elif which == "hardlink":
            os.link(target, directory / "alias")
        else:
            (directory / "extra").symlink_to(outside)
    with pytest.raises(ValueError):
        fetch.fetch_sources(*sample, offline=False)
    assert not list(outside.iterdir())


@pytest.mark.parametrize("bad", [DATA + b"!", b"TEST FILE"])
def test_bad_download_never_written(sample, bad):
    fetch._download.return_value = bad
    with pytest.raises(ValueError, match="mismatch"):
        fetch.fetch_sources(*sample, offline=False)
    assert not any(p.is_file() for p in sample[1].rglob("*"))


def test_cache_tampering_never_repaired_silently(sample):
    fetch.fetch_sources(*sample, offline=False)
    fetch._download.reset_mock()
    license_file = sample[1] / "SNS01" / "LICENSE"
    license_file.write_bytes(b"TEST FILE")
    with pytest.raises(ValueError, match="Git blob"):
        fetch.fetch_sources(*sample, offline=False)
    fetch._download.assert_not_called()
    assert license_file.read_bytes() == b"TEST FILE"


def test_second_digest_and_redirect_policy():
    with pytest.raises(ValueError, match="SHA-256"):
        fetch._verify(DATA, dict(bytes=len(DATA), git_blob_sha1=GIT, sha256="0" * 64))
    with pytest.raises(ValueError, match="redirect"):
        fetch._NoRedirect().redirect_request()
