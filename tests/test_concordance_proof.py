"""Synthetic checks against readback's exact diagnostic multiset contract."""

import json
from copy import deepcopy
from uuid import UUID

import pytest

from copperloop.blind.workorder import canonical, digest
from copperloop.concordance.proof import audit, build

KEYS = ("erc", "drc", "opens", "parity")


def detail(n):
    return dict(
        uuid=str(UUID(int=n, version=4)),
        description="Track [/PROBE0] on B.Cu",
        pos={"x": 5.125, "y": -4},
    )


def bridge(n=1):
    return dict(
        type="solder_mask_bridge",
        description="Mask aperture bridges two nets",
        severity="error",
        items=[detail(n), detail(n + 1)],
    )


def flip(row):
    return row | {"items": row["items"][::-1]}


def reports(*rows, key="drc"):
    data = {k: [] for k in KEYS}
    data[key] = list(rows)
    erc = dict(
        sheets=[dict(path="/Users/private/sheet", violations=[]), dict(violations=data["erc"])],
        date="2025-01-02T00:11:22",
    )
    drc = dict(
        source="/tmp/original.kicad_pcb",
        violations=data["drc"],
        unconnected_items=data["opens"],
        schematic_parity=data["parity"],
    )
    return erc, drc


def reference(erc, drc):
    # Native groups, preserving repeated digests. No order normalization.
    groups = dict(
        erc=[v for s in erc["sheets"] for v in s["violations"]],
        drc=drc["violations"],
        opens=drc["unconnected_items"],
        parity=drc["schematic_parity"],
    )
    return digest(
        canonical({k: sorted(digest(canonical(r)) for r in values) for k, values in groups.items()})
    )


def verify(*rows, key="drc"):
    inputs = reports(*rows, key=key)
    before = deepcopy(inputs)
    packet = build(*inputs)
    assert inputs == before
    result = audit(json.loads(canonical(packet)))
    assert result["raw"] == reference(*before)
    return result


def test_empty():
    result = verify()
    assert result["pairs"] == result["flipped"] == 0
    assert result["raw"] == result["semantic"]


def test_only_item_order_changes():
    a = bridge()
    b = flip(a)
    first, second = verify(a), verify(b)
    assert a["items"][0]["pos"] == a["items"][1]["pos"]
    assert first["raw"] != second["raw"]
    assert first["semantic"] == second["semantic"] == first["raw"]
    assert first["pairs"] == second["pairs"] == 1
    assert first["flipped"] == 0 and second["flipped"] == 1


@pytest.mark.parametrize("key", ["erc", "opens", "parity"])
def test_same_rule_elsewhere_is_opaque(key):
    a, b = bridge(), flip(bridge())
    first, second = verify(a, key=key), verify(b, key=key)
    assert first["semantic"] == first["raw"] != second["raw"] == second["semantic"]
    assert first["pairs"] == second["pairs"] == 0


@pytest.mark.parametrize(
    "rule",
    [
        "clearance",
        "shorting_items",
        "unconnected_items",
        "solder_mask_Bridge",
        "solder_mask_bridge_extra",
        "unknown",
    ],
)
def test_other_drc_items_are_order_sensitive(rule):
    a = bridge() | dict(type=rule)
    assert verify(a)["semantic"] != verify(flip(a))["semantic"]


@pytest.mark.parametrize("size", [0, 1, 3])
def test_bridges_with_other_cardinality_remain_exact(size):
    a = bridge() | dict(items=[detail(i) for i in range(size)])
    result = verify(a)
    assert result["pairs"] == 0 and result["raw"] == result["semantic"]
    if size == 3:
        assert verify(flip(a))["semantic"] != result["semantic"]


def test_real_multiplicity_and_root_sorting():
    ordinary = bridge() | dict(type="other")
    a, b = bridge(), bridge(3)
    rows = [b, a, flip(b), flip(a), ordinary, ordinary, flip(a)]
    packet = build(*reports(*rows))
    assert packet == build(*reports(*reversed(rows)))
    result = verify(*rows)
    assert result["pairs"] == 5 and result["flipped"] == 3
    assert result["semantic"] == reference(*reports(b, a, b, a, ordinary, ordinary, a))
    assert result["semantic"] != verify(*rows[:-1])["semantic"]
    assert sorted(g["order"] for g in packet["bridges"]) == ["01", "011"]


@pytest.mark.parametrize(
    "field", ["severity", "description", "item_text", "coordinate", "identity", "number_type"]
)
def test_any_other_change_remains_distinguishable(field):
    a, b = bridge(), bridge()
    item = b["items"][1]
    if field == "severity":
        b["severity"] = "warning"
    elif field == "description":
        b["description"] += "!"
    elif field == "item_text":
        item["description"] = "Pad 1 of R701"
    elif field == "coordinate":
        item["pos"]["x"] += 1e-6
    elif field == "identity":
        item["uuid"] = detail(4)["uuid"]
    else:
        item["pos"]["y"] = -4.0
    assert verify(a)["semantic"] != verify(flip(b))["semantic"]


def test_opaque_groups_and_native_metadata_are_not_disclosed():
    ordinary = bridge() | dict(
        type="clearance", description="private payload", source="/root/board", time="11:12:13"
    )
    erc, drc = reports(ordinary, bridge())
    erc["sheets"][0]["violations"].append(ordinary)
    drc["schematic_parity"].append(ordinary)
    drc["unconnected_items"].append(ordinary)
    packet = build(erc, drc)
    assert audit(packet)["raw"] == reference(erc, drc)
    text = canonical(packet).decode()
    for needle in (
        "/Users/",
        "/tmp/",
        "/root/",
        "11:12:13",
        "2025-01-02",
        "private",
        "original.kicad",
    ):
        assert needle not in text
    assert "[/PROBE0]" in text


def test_by_value_packet_ownership():
    row = bridge()
    packet = build(*reports(row))
    row["items"][0]["description"] = "changed upstream"
    before = deepcopy(packet)
    audit(packet)
    assert packet == before
    assert "changed upstream" not in canonical(packet).decode()


@pytest.mark.parametrize(
    "field,bad",
    [
        ("uuid", ""),
        ("uuid", "not-a-uuid"),
        ("uuid", str(UUID(int=0))),
        ("uuid", str(UUID(int=2**128 - 1))),
        ("uuid", detail(2)["uuid"]),
        ("uuid", True),
        ("description", ""),
        ("description", "   "),
        ("description", "/Users/private/p"),
        ("description", "C:\\local\\x"),
        ("description", "2027-01-02T04:33:22"),
        ("description", "PTH pad [/tmp/private]"),
        ("description", "newline\nhidden"),
        ("pos", dict(x=True, y=0)),
        ("pos", dict(x=1, y=float("inf"))),
        ("pos", dict(x=float("nan"), y=1)),
        ("pos", dict(x=1, y=2, z=3)),
        ("pos", dict(x=1)),
        ("untrusted", "payload"),
    ],
)
def test_invalid_row_or_rewritten_proof(field, bad):
    row = bridge()
    row["items"][0][field] = bad
    with pytest.raises(ValueError):
        build(*reports(row))
    packet = build(*reports(bridge()))
    packet["bridges"][0]["row"] = row
    with pytest.raises(ValueError):
        audit(packet)


@pytest.mark.parametrize(
    "field,value",
    [
        ("source", "file"),
        ("description", "/private/info"),
        ("items", None),
        ("severity", "unknown"),
    ],
)
def test_invalid_eligible_diagnostic_is_never_published(field, value):
    row = bridge() | {field: value}
    with pytest.raises(ValueError):
        build(*reports(row))


@pytest.mark.parametrize(
    "attack",
    [
        "extra",
        "missing",
        "fake_count",
        "count_bool",
        "version",
        "raw",
        "semantic",
        "extra_bucket",
        "unsorted_exact",
        "invalid_hash",
        "reorder_groups",
        "duplicate_group",
        "split",
        "swapped_record",
        "order",
        "unsorted_order",
        "extra_group_key",
        "extra_record_key",
        "different_rule",
        "missing_object",
        "extra_object",
        "flip_one",
        "same_hash",
    ],
)
def test_reject_noncanonical_or_forged_packets(attack):
    ordinary = bridge() | dict(type="other")
    p = build(*reports(bridge(), flip(bridge()), bridge(3), ordinary, flip(ordinary)))
    g = p["bridges"][0]
    if attack == "extra":
        p["date"] = "fake"
    elif attack == "missing":
        del p["exact"]["parity"]
    elif attack == "fake_count":
        p["pairs"] += 1
    elif attack == "count_bool":
        p["flipped"] = True
    elif attack == "version":
        p["version"] = "new"
    elif attack == "raw":
        p["raw"] = "1" * 64
    elif attack == "semantic":
        p["semantic"] = p["raw"]
    elif attack == "extra_bucket":
        p["exact"]["other"] = []
    elif attack == "unsorted_exact":
        p["exact"]["drc"].reverse()
    elif attack == "invalid_hash":
        p["exact"]["erc"] = ["A" * 64]
    elif attack == "reorder_groups":
        p["bridges"].reverse()
    elif attack == "duplicate_group":
        p["bridges"].append(g)
    elif attack == "split":
        p["exact"]["drc"] = sorted([*p["exact"]["drc"], digest(canonical(g["row"]))])
    elif attack == "swapped_record":
        g["row"] = flip(g["row"])
    elif attack == "order":
        g["order"] = "1x"
    elif attack == "unsorted_order":
        next(v for v in p["bridges"] if v["order"] == "01")["order"] = "10"
    elif attack == "extra_group_key":
        g["other"] = 0
    elif attack == "extra_record_key":
        g["row"]["extra"] = 0
    elif attack == "different_rule":
        g["row"]["type"] = "clearance"
    elif attack == "missing_object":
        g["row"]["items"].pop()
    elif attack == "extra_object":
        g["row"]["items"].append(detail(7))
    elif attack == "flip_one":
        next(v for v in p["bridges"] if v["order"] == "01")["order"] = "00"
    elif attack == "same_hash":
        p["raw"] = p["semantic"]
    with pytest.raises(ValueError):
        audit(p)


def test_canonical_uuid_spelling_and_reserved_ids():
    row = bridge()
    row["items"][0]["uuid"] = "11111111-1111-1111-1111-111111111111"
    assert verify(row)["semantic"] == verify(flip(row))["semantic"]
    for uid in ("AAAAAAAA-AAAA-4AAA-8AAA-AAAAAAAAAAAA", "1" * 32, "1" * 36, "0" * 36):
        row["items"][0]["uuid"] = uid
        with pytest.raises(ValueError):
            build(*reports(row))


@pytest.mark.parametrize("malformed", [None, {}, [], True, {"raw": "0" * 64}])
def test_audit_is_total_over_malformed_packet_shapes(malformed):
    with pytest.raises(ValueError):
        audit(malformed)


def test_every_orientation_combination_reconstructs_native_multiset():
    rows = [bridge(i) for i in range(1, 10, 2)]
    expected = reference(*reports(*rows))
    raw = set()
    for mask in range(1 << len(rows)):
        variants = [flip(v) if mask & (1 << i) else v for i, v in enumerate(rows)]
        result = verify(*variants)
        assert result["semantic"] == expected
        assert result["flipped"] == mask.bit_count()
        raw.add(result["raw"])
    assert len(raw) == 1 << len(rows)
