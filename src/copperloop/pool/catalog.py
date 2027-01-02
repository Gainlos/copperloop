"""Preassign independent sources and pin public data files from Git tree identities."""

import hashlib
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote

from ..blind.workorder import digest, parse
from ..intake import fetch
from ..suite.pack import require

CACHE = Path.home() / ".local/share/copperloop/v1.3.1/sources"
FAMILIES = ("digital_controller", "indicator_display", "power", "sensing_interface")
SALT = "CopperLoop/pool/1/"


def order(row):
    return digest((SALT + row["repo"].casefold()).encode())


def assign(rows, previous):
    ids = set()
    owners = set()
    designs = set()
    for row in [*previous, *rows]:
        fetch._validate(row)
        owner = row["repo"].casefold().split("/")[0]
        require(owner not in owners and row["id"] not in ids, "duplicate_source")
        owners.add(owner)
        ids.add(row["id"])
        blobs = row["git_blobs"]
        require(
            set(fetch._sizes(row)) == blobs.keys()
            and all(re.fullmatch("[a-f0-9]{40}", v) for v in blobs.values()),
            "incomplete_blob_metadata",
        )
        for key in ("pcb", "schematic"):
            sha = blobs[row[key]]
            require(sha not in designs, "duplicate_primary_design")
            designs.add(sha)
        require(row["family"] in FAMILIES, "unknown_family")
    result = []
    for family in FAMILIES:
        pool = sorted((row for row in rows if row["family"] == family), key=order)
        require(len(pool) >= 2, "insufficient_family")
        for i, row in enumerate(pool):
            result.append(row | dict(split="holdout" if i % 2 else "dev"))
    return result


def previous(folder):
    legacy = folder.parent / "v38"
    return [
        row | dict(git_blobs={k["path"]: k["git_blob_sha1"] for k in meta["files"]})
        for row, meta in zip(
            fetch.read_manifest(legacy / "sources.json"),
            fetch.read_lock(legacy / "sources.json", legacy / "source-lock.json")["sources"],
            strict=True,
        )
    ]


def collection(folder):
    rows = parse((folder / "sources.json").read_bytes())
    require(rows == assign(rows, previous(folder)), "changed_split")
    return rows


def materialize(row, cache):
    root = cache / row["id"]
    files = []
    url = f"https://raw.githubusercontent.com/{row['repo']}/{row['commit']}/"
    for name, size in fetch._sizes(row).items():
        path = root / name
        with fetch._directory(path.parent, True) as fd:
            try:
                code = os.open(path.name, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd)
            except FileNotFoundError:
                for retry in range(3):
                    try:
                        data = fetch._download(url + quote(name), size)
                        break
                    except OSError:
                        if retry == 2:
                            raise
                        time.sleep(1 + retry)
                require(len(data) == size, "size_mismatch")
                expected = row["git_blobs"][name]
                observed = hashlib.sha1(
                    f"blob {size}\0".encode() + data, usedforsecurity=False
                ).hexdigest()
                require(expected == observed, "git_blob_mismatch")
                code = os.open(
                    path.name,
                    os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW,
                    mode=0o600,
                    dir_fd=fd,
                )
                with os.fdopen(code, "wb") as stream:
                    stream.write(data)
            else:
                with os.fdopen(code, "rb") as stream:
                    data = stream.read(size + 1)
            record = dict(
                path=name, bytes=size, git_blob_sha1=row["git_blobs"][name], sha256=digest(data)
            )
            fetch._check_file(fd, record, url, True)
            files.append(record)
    return dict(id=row["id"], files=files)


def collect(folder, cache):
    """Only the initial custodian operation downloads unpinned SHA-256 bytes.
    Every file already has a locked upstream Git object ID and byte length.
    """

    def one(row):
        try:
            return materialize(row, cache)
        except (OSError, ValueError) as exc:
            return dict(id=row["id"], issue=type(exc).__name__)

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(one, collection(folder)))


def check_entry(entry, row):
    require(entry["id"] == row["id"], "file_owner")
    if "issue" in entry:
        require(
            set(entry) == {"id", "issue"} and re.fullmatch("[A-Za-z]{1,40}", entry["issue"]),
            "acquisition",
        )
        return
    require(set(entry) == {"id", "files"}, "source_fields")
    for item, (path, size) in zip(entry["files"], fetch._sizes(row).items(), strict=True):
        require(
            item
            == dict(
                path=path, bytes=size, git_blob_sha1=row["git_blobs"][path], sha256=item["sha256"]
            )
            and re.fullmatch("[a-f0-9]{64}", item["sha256"]),
            "changed_file",
        )


def verify_cache(row, entry, cache, *, online=False):
    check_entry(entry, row)
    if "issue" in entry:
        return
    url = f"https://raw.githubusercontent.com/{row['repo']}/{row['commit']}/"
    for record in entry["files"]:
        path = cache / entry["id"] / record["path"]
        with fetch._directory(path.parent, online) as fd:
            fetch._check_file(fd, record, url, not online)
