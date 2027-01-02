"""Link measured product outcomes by exact saved-board identity and audit split leakage."""

import gzip
import json
from collections import defaultdict
from hashlib import sha256

from ..expansion import audit as supply
from ..fabrication import audit as fabrication
from ..functional.grade import write_json
from . import ledger
from .audit import read
from .pack import digest, require


def sources(root):
    """Use the input behind each ledger record. No join on abbreviated board IDs."""
    rows = []

    def add(ident, native, path, ix):
        rows.append(dict(id=ident, saved=native.get("saved_sha256"), file=path, ordinal=ix))

    for key in ("v16", "v17"):
        path = key + "/controls/measurements.json"
        for i, t in enumerate(read(root / path)):
            add(t.get("task", "D05") + "/" + t["arm"], t["evidence"].get("native", {}), path, i)
    path = "v23/controls/" + supply.EVIDENCE
    with gzip.open(root / path) as f:
        data = f.read(supply.MAX_ARCHIVE + 1)
    require(
        len(data) <= supply.MAX_ARCHIVE
        and sha256(data).hexdigest() == read(root / "v23/controls/summary.json")["readings_sha256"],
        "Invalid supply records",
    )
    for i, t in enumerate(json.loads(data)["readings"]):
        add("P01/" + t["id"], t["board"], path, i)
    path = "v18/controls/samples.json"
    for i, t in enumerate(read(root / path)["trials"]):
        add(
            f"W01/{t['board']}-{t['controller']}",
            t.get("board_data", {}).get("native", {}),
            path,
            i,
        )
    return rows


def partitions(groups, *, exclude_starters):
    """All nonempty train/test splits of whole work orders, counting the two roles separately."""
    related = {}
    for members in groups.values():
        tasks = {
            r["task"]
            for r in members
            if not exclude_starters or r["arm"].split("-")[0] not in ("blank", "link")
        }
        for task in tasks:
            related.setdefault(task, set()).update(tasks)
    components = []
    unseen = set(related)
    while unseen:
        included = set()
        pending = {min(unseen)}
        while pending:
            key = pending.pop()
            included.add(key)
            pending.update(related[key] - included)
        components.append(sorted(included))
        unseen -= included
    return dict(
        components=components,
        valid=max(0, 2 ** len(components) - 2),
        possible=max(0, 2 ** len(related) - 2),
    )


def link(records, measurements, plots):
    cards = {r["id"]: r for r in records if r["archive"] in ("v16", "v17", "v18", "v23")}
    fresh = {t["task"] + "/" + t["arm"]: t for t in plots}
    require(
        len(cards) == len(measurements)
        and set(cards) == {r["id"] for r in measurements}
        and len(fresh) == len(plots)
        and set(fresh) == {k for k, c in cards.items() if c["task"] != "W01"},
        "Incomplete artifact pairing",
    )
    groups = defaultdict(list)
    absent = []
    for row in measurements:
        key, saved = row["id"], row["saved"]
        card = cards[key]
        if key in fresh:
            require(
                fresh[key].get("saved") == saved, "Plotted board differs from original measurement"
            )
        if saved is None:
            require(card["status"] in ("invalid_artifact", "invalid_firmware"), "Missing board")
            absent.append(key)
            continue
        groups[saved].append(
            dict(
                **row,
                task=card["task"],
                arm=card["arm"],
                passed=card["passed"],
                status=card["status"],
                direct=key in fresh,
            )
        )
    files = []
    for tag, members in sorted(groups.items()):
        cam = {fresh[m["id"]]["passed"] for m in members if m["direct"]}
        require(
            len(cam) == 1 and None not in cam, "Missing or contradictory manufacturing evidence"
        )
        results = {m["passed"] for m in members}
        fw = [m for m in members if m["task"] == "W01"]
        files.append(
            dict(
                saved=tag,
                cam=cam.pop(),
                mixed=len(results) > 1,
                mixed_programs=len({r["passed"] for r in fw}) > 1,
                mixed_briefs=len({r["passed"] for r in members if r["direct"]}) > 1,
                members=members,
            )
        )
    matched = [r for row in files for r in row["members"]]
    return dict(
        protocol="copperloop-board-reuse-1",
        scope="development_controls",
        cards_sha256=digest(cards),
        plots_sha256=digest(plots),
        submissions=len(measurements),
        matched=len(matched),
        missing=absent,
        direct=sum(r["direct"] for r in matched),
        distinct=len(groups),
        mixed=sum(t["mixed"] for t in files),
        mixed_programs=sum(t["mixed_programs"] for t in files),
        mixed_briefs=sum(t["mixed_briefs"] for t in files),
        fabrication_met=sum(t["cam"] for t in files),
        splits=partitions(groups, exclude_starters=False),
        without_starters=partitions(groups, exclude_starters=True),
        files=files,
    )


def build(root, *, cached_cards=None):
    if cached_cards is None:
        ledger.check(root, root / "v27/ledger")
        cached_cards = read(root / "v27/ledger/cards.json")["records"]
    plots = fabrication.check(root / "v30/controls")["trials"]
    return link(cached_cards, sources(root), plots)


def audit(root, *, out=None, cached_cards=None):
    data = build(root, cached_cards=cached_cards)
    if out:
        out.parent.mkdir(parents=True, exist_ok=True)
        write_json(out, data)
    else:
        require(
            digest(read(root / "v31/lineage.json")) == digest(data), "Board reuse summary differs"
        )
    return data
