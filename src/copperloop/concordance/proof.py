"""Minimal replay witness for one reversible KiCad DRC diagnostic.

Only an eligible bridge row is disclosed. Pin audit(packet)["raw"] against
the independently recorded native digest before using the semantic digest.
"""

import math
import re
from copy import deepcopy
from uuid import UUID

from copperloop.blind.workorder import canonical, digest

VERSION = "copperloop-mask-pair-1"
_BUCKETS = ("erc", "drc", "opens", "parity")
_RULE = "solder_mask_bridge"
_HASH = re.compile("[0-9a-f]{64}")
_NET = re.compile(r"\[/[A-Za-z0-9_+~-][A-Za-z0-9_.+~-]*\]")
_PRIVATE = re.compile(r"[/\\]|\d{4}-\d\d?-\d\d?|\d\d?:\d\d")


def _require(valid, reason):
    if not valid:
        raise ValueError(reason)


def _fields(obj, names):
    _require(type(obj) is dict and obj.keys() == names, "witness_fields")


def _hash(obj):
    return digest(canonical(obj))


def _text(s):
    # A single bracketed, flat KiCad net such as [/PROBE0] is safe to retain.
    _require(
        type(s) is str
        and 0 < len(s) <= 512
        and s.strip()
        and s.isprintable()
        and not _PRIVATE.search(_NET.sub("", s)),
        "unsafe_description",
    )


def _pair(row):
    _fields(row, {"type", "severity", "description", "items"})
    _require(
        row["type"] == _RULE and row["severity"] in ("error", "warning", "ignore", "exclusion"),
        "unexpected_diagnostic",
    )
    _text(row["description"])
    items = row["items"]
    _require(type(items) is list and len(items) == 2, "item_count")
    for obj in items:
        _fields(obj, {"description", "uuid", "pos"})
        _text(obj["description"])
        uid = obj["uuid"]
        _require(type(uid) is str and len(uid) == 36, "invalid_uuid")
        try:
            identity = UUID(uid)
        except ValueError:
            raise ValueError("invalid_uuid") from None
        _require(str(identity) == uid and identity.int not in (0, (1 << 128) - 1), "invalid_uuid")
        _fields(obj["pos"], {"x", "y"})
        for n in obj["pos"].values():
            _require(type(n) in (int, float) and math.isfinite(n), "invalid_coordinate")
    a, b = (v["uuid"] for v in items)
    _require(a != b, "duplicate_identity")
    return a > b


def _flip(row):
    return row | {"items": row["items"][::-1]}


def _summary(exact, bridges):
    _fields(exact, set(_BUCKETS))
    for group in exact.values():
        _require(
            type(group) is list
            and all(type(x) is str and _HASH.fullmatch(x) for x in group)
            and group == sorted(group),
            "exact_inventory",
        )
    _require(type(bridges) is list, "bridge_groups")
    ordinary = set(exact["drc"])
    raw, semantic = list(exact["drc"]), list(exact["drc"])
    previous = ""
    pairs = flipped = 0
    for item in bridges:
        _fields(item, {"row", "order"})
        row, order = item["row"], item["order"]
        _require(not _pair(row), "unsorted_items")
        _require(type(order) is str and order and re.fullmatch("0*1*", order), "invalid_order")
        normal, swapped = _hash(row), _hash(_flip(row))
        _require(previous < normal, "duplicate_or_unsorted_bridge")
        _require(ordinary.isdisjoint((normal, swapped)), "split_bridge")
        previous = normal
        n = order.count("1")
        pairs += len(order)
        flipped += n
        raw.extend([normal] * (len(order) - n))
        raw.extend([swapped] * n)
        semantic.extend([normal] * len(order))
    return dict(
        raw=_hash(exact | {"drc": sorted(raw)}),
        semantic=_hash(exact | {"drc": sorted(semantic)}),
        pairs=pairs,
        flipped=flipped,
    )


def build(erc, drc) -> dict:
    """Construct a canonical packet without retaining file or sheet metadata."""
    try:
        sheets = erc["sheets"]
        _require(
            type(sheets) is list and all(type(s["violations"]) is list for s in sheets),
            "erc_sheets",
        )
        groups = dict(
            erc=[v for s in sheets for v in s["violations"]],
            drc=drc["violations"],
            opens=drc["unconnected_items"],
            parity=drc["schematic_parity"],
        )
        exact = {key: [] for key in _BUCKETS}
        by_hash = {}
        for key, values in groups.items():
            _require(type(values) is list, "diagnostic_group")
            for row in values:
                _require(type(row) is dict, "diagnostic")
                if key == "drc" and row.get("type") == _RULE:
                    _require(type(row.get("items")) is list, "items")
                    if len(row["items"]) == 2:
                        reversed_pair = _pair(row)
                        normal = _flip(row) if reversed_pair else row
                        h = _hash(normal)
                        if h not in by_hash:
                            by_hash[h] = dict(row=deepcopy(normal), order=[])
                        by_hash[h]["order"].append("1" if reversed_pair else "0")
                        continue
                exact[key].append(_hash(row))
            exact[key].sort()
        bridges = [
            dict(row=v["row"], order="".join(sorted(v["order"])))
            for _, v in sorted(by_hash.items())
        ]
        return dict(version=VERSION, exact=exact, bridges=bridges, **_summary(exact, bridges))
    except (KeyError, TypeError, OverflowError, RecursionError) as exc:
        raise ValueError("invalid_diagnostics") from exc


def audit(packet) -> dict:
    """Recompute both digests, order counts and multiplicities using only the packet."""
    try:
        _fields(packet, {"version", "exact", "bridges", "raw", "semantic", "pairs", "flipped"})
        _require(packet["version"] == VERSION, "version")
        result = _summary(packet["exact"], packet["bridges"])
        for key, value in result.items():
            _require(type(packet[key]) is type(value) and packet[key] == value, "claim_mismatch")
        return result
    except (KeyError, TypeError, OverflowError, RecursionError) as exc:
        raise ValueError("invalid_witness") from exc
