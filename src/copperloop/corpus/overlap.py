"""Check for *known* cross-pool project overlap. Never certify independence."""

import json
import re
from collections import Counter
from hashlib import sha256
from pathlib import PurePosixPath

from .screen import PROTOCOL, groups


def _valid_row(row):
    if not isinstance(row, dict) or not isinstance(row.get("board"), str):
        return False
    path = PurePosixPath(row["board"])
    if path.is_absolute() or ".." in path.parts or path.suffix != ".kicad_pcb":
        return False
    if row.get("family") != (path.parts[0] if len(path.parts) > 1 else path.stem):
        return False
    if not isinstance(row.get("hashes"), dict) or not isinstance(row.get("status"), str):
        return False
    hashes = list(row["hashes"].values())
    if row.get("geometry") is not None:
        hashes.append(row["geometry"])
    return all(isinstance(h, str) and re.fullmatch("[a-f0-9]{64}", h) for h in hashes)


def _read(data):
    doc = json.loads(data)
    if not isinstance(doc, dict) or doc.get("protocol") != PROTOCOL:
        raise ValueError("Expected screen protocol 1")
    rows = doc.get("rows")
    if not isinstance(rows, list) or not rows or not all(map(_valid_row, rows)):
        raise ValueError("Invalid screen rows")
    if (
        len({r["board"] for r in rows}) != len(rows)
        or doc.get("groups") != groups(rows)
        or doc.get("counts") != Counter(r["status"] for r in rows)
    ):
        raise ValueError("Inconsistent screen counts, grouping or paths")
    return rows


def compare(first: bytes, second: bytes):
    rows = [
        dict(row, board=f"{prefix}/{row['board']}", family=row["family"].casefold())
        for prefix, data in (("a", first), ("b", second))
        for row in _read(data)
    ]
    clusters = groups(rows)
    shared = [g for g in clusters if g[0].startswith("a/") and g[-1].startswith("b/")]
    missing = sorted(
        row["board"] for row in rows if not row.get("geometry") or ".kicad_pcb" not in row["hashes"]
    )
    return {
        "protocol": "copperloop-overlap-1",
        "screen_sha256": [sha256(d).hexdigest() for d in (first, second)],
        "boards": len(rows),
        "groups": len(clusters),
        "shared_groups": shared,
        "incomplete_fingerprints": missing,
        "verdict": "overlap" if shared else "incomplete" if missing else "no_known_match",
    }


def run(args):
    result = compare(args.first.read_bytes(), args.second.read_bytes())
    args.out.parent.mkdir(exist_ok=True, parents=True)
    with args.out.open("x", encoding="utf8") as stream:
        json.dump(result, stream, indent=2)
        stream.write("\n")
    print(
        result["verdict"],
        len(result["shared_groups"]),
        "shared groups,",
        len(result["incomplete_fingerprints"]),
        "incomplete fingerprints",
    )
    return int(result["verdict"] != "no_known_match")
