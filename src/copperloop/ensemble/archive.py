"""Offline results, full native observations and independently checked conflict evidence."""

import gzip

from ..blind.workorder import canonical, digest, parse
from ..chord.study import pin
from ..revision import core
from ..transferlab.contract import need
from . import audit, study

POLICY = "80e5da4baf845dd35cccb416a0458cfc5fe117c18316aa017739185bd960acab"
RESULTS = "57c13b943790c84d51b39b581f52baa6bbca7bd4abf4912339082e3b37a4d55f"
NAMES = ("setup", "measurements", "proofs")


def pinned(folder):
    config = study.policy(folder)
    need(
        pin(config) == POLICY and canonical(config) == (folder / "protocol.json").read_bytes(),
        "multi_protocol",
    )
    return config


def load(folder):
    pinned(folder)
    seal = core._read_record(folder / "results.lock")
    need(pin(seal) == RESULTS, "multi_lock")
    pieces = {}
    for name in NAMES:
        path = folder / (name + ".json.gz")
        need(not path.is_symlink() and path.stat().st_size < 2_000_000, "compressed_input")
        raw = path.read_bytes()
        need(digest(raw) == seal[name], "input_digest")
        content = gzip.decompress(raw)
        need(digest(content) == seal["first"][name] == seal["second"][name], "batch_match")
        pieces[name] = parse(content)
    data = pieces["measurements"]
    need(data["policy"] == POLICY, "batch_protocol")
    summary = audit.grade(pieces["setup"], pieces["proofs"], data)
    need(
        pin(summary) == seal["summary"]
        and (folder / "summary.json").read_bytes() == canonical(summary),
        "aggregate",
    )
    return summary, pieces


def project(summary, pieces, key, arm):
    need(summary["records"][key]["outcomes"][arm]["status"] == "delivered", "not_deliverable")
    setup = pieces["setup"]
    trial = setup["orders"][key]["trials"][arm]
    return audit.recover(key, trial, setup)[1]
