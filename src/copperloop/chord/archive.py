"""Two independent observations of one public synthetic product, compared bytewise."""

import gzip

from ..blind.workorder import canonical, digest, parse
from ..engineering.review import fingerprint
from ..revision import core
from ..transferlab.contract import need
from . import audit, decoder, study

POLICY = "d3715b868c7e416af176933ca730d25870712ce3e996e99b51c35225549d735f"
RESULTS = "900a27e1b0201cb0c67119e89cd60f9768631657daeb84ef7234fe5c970d34dd"
FILES = ("measurements.json.gz", "repeat.json.gz", "summary.json")


def pinned(folder):
    config = study.policy(folder)
    need(
        study.pin(config) == POLICY
        and (folder / "protocol.json").read_bytes() == canonical(config),
        "chord_protocol",
    )
    return config


def load(folder):
    pinned(folder)
    seal = core._read_record(folder / "results.lock")
    need(study.pin(seal) == RESULTS and set(seal) == set(FILES), "chord_ledger")
    blobs = {}
    for name in FILES:
        path = folder / name
        need(path.stat().st_size < 2_000_000 and not path.is_symlink(), "archive_size")
        raw = path.read_bytes()
        need(digest(raw) == seal[name], "chord_evidence")
        blobs[name] = raw
    raw = gzip.decompress(blobs[FILES[0]])
    need(raw == gzip.decompress(blobs[FILES[1]]), "repeat")
    data = parse(raw)
    need(data["policy"] == POLICY, "batch_policy")
    items = study.kit()
    summary = audit.assess(data, items)
    need(canonical(summary) == blobs["summary.json"], "chord_totals")
    return summary, data, items


def submission(summary, items, key):
    panels, rows, _ = items
    result = summary["outcomes"][key]
    need(result["status"] == "pass", "failed_order")
    hardware = panels[result["board"]]
    files = {**hardware, decoder.FILE: decoder.emit(rows[key]["table"])}
    need(result["submission"] == fingerprint(files), "export")
    return files
