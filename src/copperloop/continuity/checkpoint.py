"""Single-writer local storage for a trusted client's independently retained state."""

import os
from pathlib import Path
from tempfile import NamedTemporaryFile

from ..blind.workorder import canonical, digest, parse
from ..studio import ledger
from ..studio.tools import need
from .client import Client


def save(folder: Path, client: Client):
    """Return the digest to be retained outside the untrusted session directory."""
    need(folder.is_dir() and not folder.is_symlink(), "checkpoint_dir")
    raw = canonical(client.snapshot())
    key = digest(raw)
    path = folder / (key + ".json")
    if path.exists():
        need(ledger.load(path, 256000) == raw, "checkpoint_collision")
        return key
    with NamedTemporaryFile(dir=folder, delete=False) as handle:
        handle.write(raw)
        handle.flush()
        os.fsync(handle.fileno())
    try:
        os.replace(handle.name, path)
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)
    finally:
        Path(handle.name).unlink(missing_ok=True)
    return key


def restore(folder, expected):
    need(folder.is_dir() and not folder.is_symlink(), "checkpoint_dir")
    need(
        type(expected) is str
        and len(expected) == 64
        and all(c in "0123456789abcdef" for c in expected),
        "checkpoint_digest",
    )
    raw = ledger.load(folder / (expected + ".json"), 256000)
    need(digest(raw) == expected, "checkpoint_drift")
    return Client.restore(parse(raw), expected)
