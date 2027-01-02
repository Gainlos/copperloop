"""Materialize the frozen v1.3 source catalog. No branch lookups, imports or execution.

The release lock records GitHub's regular-file tree entries at each immutable commit.
Both lock and catalog are pinned independently. A missing lock is never reconstructed
from local content. Use a separate working copy for native KiCad checks.
"""

import hashlib
import json
import os
import re
import stat
from contextlib import contextmanager, suppress
from pathlib import Path
from urllib.parse import quote
from urllib.request import HTTPRedirectHandler, build_opener

_DOCS = Path(__file__).resolve().parents[3] / "docs/evaluation/v38"
DEFAULT_MANIFEST = _DOCS / "sources.json"
DEFAULT_LOCK = _DOCS / "source-lock.json"
DEFAULT_CACHE = Path.home() / ".local/share/copperloop/v1.3.0/sources"
MANIFEST_SHA256 = "2999fef2d1d53e22ee97c4fa9613d4c79867986a95290636e73b0a34710ea06e"
LOCK_SHA256 = "347ff37071eb13b6ecb6c98d5b02bb3ec3e5e83e9231dff4f4a0331f2a7f1776"


def _pinned(path, digest):
    if path.is_symlink() or not path.is_file() or path.stat().st_size > 1_000_000:
        raise ValueError("missing or unsafe source metadata")
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError("changed source metadata")
    return json.loads(raw)


def _sizes(row):
    """Reject aliases, path traversals and cases where a file also names a directory."""
    files, directories = {}, {}
    for field in ("bytes", "auxiliary_paths_bytes"):
        for path, size in row[field].items():
            parts = path.split("/")
            if not all(
                re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._ -]*", s) and not s.endswith((".", " "))
                for s in parts
            ):
                raise ValueError("unsafe source path")
            if type(size) is not int or not 0 < size <= 4_000_000:
                raise ValueError("invalid source size")
            for i in range(1, len(parts)):
                directory = "/".join(parts[:i])
                key = directory.casefold()
                if directories.setdefault(key, directory) != directory or key in files:
                    raise ValueError("conflicting source directories")
            key = path.casefold()
            if key in files or key in directories:
                raise ValueError("duplicate source path")
            files[key] = (path, size)
    return dict(files.values())


def _validate(row):
    repo, rev = row["repo"], row["commit"]
    if (
        not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9][A-Za-z0-9_.-]*", repo)
        or not re.fullmatch(r"[0-9a-f]{40}", rev)
        or not re.fullmatch(r"[A-Z]{3}[0-9]{2}", row["id"])
    ):
        raise ValueError("invalid source identity")
    sizes = _sizes(row)
    root = f"https://github.com/{repo}"
    links = {kind: row[kind] for kind in ("pcb", "schematic", "project")}
    links.update(readme="README.md", license=row["license_path"])
    if "notice_path" in row:
        links["notice"] = row["notice_path"]
    urls = {f"{k}_url": f"{root}/blob/{rev}/{quote(p)}" for k, p in links.items()}
    urls["tree_url"] = f"{root}/tree/{rev}"
    page, _, lines = row["license_evidence_url"].partition("#")
    if page != urls["readme_url"] or not re.fullmatch(r"L[0-9]+-L[0-9]+", lines):
        raise ValueError("invalid license evidence")
    if any(row.get(key) != value for key, value in urls.items()):
        raise ValueError("unexpected GitHub URL")
    if not (set(links.values()) | set(row["extra_schematics"])) <= sizes.keys():
        raise ValueError("missing source or license")


def read_manifest(manifest: Path = DEFAULT_MANIFEST) -> list[dict]:
    data = _pinned(manifest, MANIFEST_SHA256)
    rows = data["candidates"] + data["reserves"]
    for row in rows:
        _validate(row)
    if len({r["id"] for r in rows}) != len(rows):
        raise ValueError("duplicate source id")
    return rows


def read_lock(manifest: Path = DEFAULT_MANIFEST, lock_path: Path = DEFAULT_LOCK) -> dict:
    """Validate provenance and all paths before accessing the cache or network."""
    rows = read_manifest(manifest)
    lock = _pinned(lock_path, LOCK_SHA256)
    if lock["schema"] != "copperloop.source-lock.v1" or lock["manifest_sha256"] != MANIFEST_SHA256:
        raise ValueError("unrelated source lock")
    for row, source in zip(rows, lock["sources"], strict=True):
        if any(row[k] != source[k] for k in ("id", "repo", "commit")):
            raise ValueError("wrong source order or identity")
        files = source["files"]
        if [(f["path"], f["bytes"]) for f in files] != list(_sizes(row).items()):
            raise ValueError("wrong file order, size or coverage")
    return lock


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        raise ValueError("source redirects forbidden")


def _download(url, size):
    with build_opener(_NoRedirect()).open(url, timeout=30) as response:
        if response.geturl() != url or response.status != 200:
            raise ValueError("unexpected upstream response")
        return response.read(size + 1)


def _verify(blob, record):
    if len(blob) != record["bytes"]:
        raise ValueError("source size mismatch")
    git = hashlib.sha1(f"blob {len(blob)}\0".encode() + blob, usedforsecurity=False)
    if git.hexdigest() != record["git_blob_sha1"]:
        raise ValueError("Git blob mismatch")
    if hashlib.sha256(blob).hexdigest() != record["sha256"]:
        raise ValueError("source SHA-256 mismatch")


@contextmanager
def _directory(path, create):
    """Walk directory descriptors, never following a symlink or resolving '..'."""
    absolute = path.absolute()
    if ".." in absolute.parts:
        raise ValueError("unsafe cache path")
    flags = os.O_DIRECTORY | os.O_RDONLY | os.O_NOFOLLOW
    fd = os.open(absolute.anchor, flags)
    try:
        for part in absolute.parts[1:]:
            if create:
                with suppress(FileExistsError):
                    os.mkdir(part, mode=0o700, dir_fd=fd)
            child = os.open(part, flags, dir_fd=fd)
            os.close(fd)
            fd = child
        yield fd
    finally:
        os.close(fd)


def _check_file(directory, record, base_url, offline):
    name = Path(record["path"]).name
    flags = os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK
    try:
        fd = os.open(name, flags, dir_fd=directory)
    except FileNotFoundError:
        if offline:
            raise
        blob = _download(base_url + quote(record["path"]), record["bytes"])
        _verify(blob, record)
        # Exclusive creation prevents replacing an existing file, link or concurrent writer.
        flags = os.O_WRONLY | os.O_NOFOLLOW | os.O_CREAT | os.O_EXCL
        fd = os.open(name, flags, mode=0o600, dir_fd=directory)
        with os.fdopen(fd, "wb") as stream:
            stream.write(blob)
        return
    with os.fdopen(fd, "rb") as stream:
        info = os.fstat(fd)
        if not stat.S_ISREG(info.st_mode) or info.st_nlink != 1:
            raise ValueError("unsafe cache file")
        _verify(stream.read(record["bytes"] + 1), record)


def fetch_sources(
    manifest: Path = DEFAULT_MANIFEST,
    cache_root: Path = DEFAULT_CACHE,
    lock_path: Path = DEFAULT_LOCK,
    *,
    offline: bool = True,
) -> dict:
    """Verify every frozen file. Explicit online mode only fills missing entries."""
    if type(offline) is not bool:
        raise ValueError("offline must be a boolean")
    lock = read_lock(manifest, lock_path)
    for source in lock["sources"]:
        root = cache_root / source["id"]
        url = f"https://raw.githubusercontent.com/{source['repo']}/{source['commit']}/"
        children = {}
        for record in source["files"]:
            path = root / record["path"]
            for parent in path.parents:
                children.setdefault(parent, set()).add(path.relative_to(parent).parts[0])
                if parent == root:
                    break
            try:
                with _directory(path.parent, not offline) as fd:
                    _check_file(fd, record, url, offline)
            except (ValueError, OSError) as exc:
                reason = type(exc).__name__ if isinstance(exc, OSError) else str(exc)
                raise ValueError(f"{source['id']} {record['path']}: {reason}") from None
        for parent, names in children.items():
            with _directory(parent, False) as fd:
                if set(os.listdir(fd)) != names:
                    raise ValueError(f"unexpected cache entries in {source['id']}")
    return lock
