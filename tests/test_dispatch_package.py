"""Synthetic, in-memory C7 package tests. No native tooling or electrical verdicts."""

import hashlib
import json

import pytest

from copperloop.comparator import assembly
from copperloop.dispatch import package

# Different values exercise all four optional change fields, not feasibility.
LEFT = {"station": "left", "design": ["TLV7041DBVR", 82, 120, 220, 0]}
ECO = {"station": "eco", "design": ["TLV7041DBVR", 120, 82, 470, 2.2]}


def sha(data):
    return hashlib.sha256(data).hexdigest()


def encode(item):
    return (json.dumps(item, sort_keys=True, separators=(",", ":")) + "\n").encode("ascii")


def native(files, station):
    prefix = f"{station}/project/"
    return {p[len(prefix) :]: data for p, data in files.items() if p.startswith(prefix)}


def check_hashes(files):
    index = json.loads(files["index.json"])
    assert index["version"] == 1
    assert index["differences_sha256"] == sha(files["differences.csv"])
    for record in index["assemblies"]:
        station = record["station"]
        local = files[f"{station}/identity.json"]
        assert sha(local) == record["identity_sha256"]
        assert json.loads(local) == {
            k: record[k] for k in ("part_number", "station", "project_sha256")
        }
        hashes = {p: sha(data) for p, data in native(files, station).items()}
        assert record["files_sha256"] == hashes and record["project_sha256"] == sha(encode(hashes))


@pytest.mark.parametrize(("row", "other"), [(LEFT, "eco"), (ECO, "left")])
def test_single_station_keeps_native_files_and_no_other_station(row, other):
    station = row["station"]
    files = package.emit([row])
    assert package.inspect(files) == [row]
    assert native(files, station) == assembly.emit(row["design"])
    assert set(files) == {"index.json", "differences.csv", f"{station}/identity.json"} | {
        f"{station}/project/{p}" for p in assembly.emit(row["design"])
    }
    check_hashes(files)
    index = json.loads(files["index.json"])
    assert [r["station"] for r in index["assemblies"]] == [station]
    assert len(files["differences.csv"].splitlines()) == 1
    for path in ("index.json", "differences.csv", f"{station}/identity.json"):
        assert other.encode() not in files[path].lower()
        for forbidden in (b"load_k", b"current_limit", b"verdict", b"feasible", b"score"):
            assert forbidden not in files[path].lower()


def test_two_station_order_and_full_change_sheet():
    variants = [ECO, LEFT]
    raw = encode(variants)
    files = package.emit(variants)
    assert encode(variants) == raw
    assert files == package.emit([LEFT, ECO])
    assert package.inspect(dict(reversed(files.items()))) == [LEFT, ECO]
    check_hashes(files)
    left, eco = json.loads(files["index.json"])["assemblies"]
    assert left["station"] == "left" and eco["station"] == "eco"
    header, *changes = files["differences.csv"].decode().splitlines()
    for rec in (left, eco):
        assert rec["part_number"] in header
        assert native(files, rec["station"]) == native(
            package.emit([LEFT if rec["station"] == "left" else ECO]), rec["station"]
        )
    assert changes == ["R1,82k,120k", "R2,120k,82k", "R3,220k,470k", "R4,ABSENT,2.2k"]
    assert b"R4," not in files["left/project/bom.csv"]
    assert b"R4,2.2k," in files["eco/project/bom.csv"]


def test_same_project_still_has_two_noninterchangeable_identities():
    files = package.emit([LEFT, dict(LEFT, station="eco")])
    left, eco = json.loads(files["index.json"])["assemblies"]
    assert left["part_number"] != eco["part_number"]
    assert left["project_sha256"] == eco["project_sha256"]
    assert len(files["differences.csv"].splitlines()) == 1
    files["left/identity.json"] = files["eco/identity.json"]
    with pytest.raises(ValueError):
        package.inspect(files)


def test_changed_variant_relabels_only_its_own_station():
    pair = package.emit([LEFT, ECO])
    updated = package.emit([LEFT, dict(ECO, design=[*ECO["design"][:-1], 4.7])])
    for p in pair:
        if p.startswith("left/"):
            assert updated[p] == pair[p]
    a, b = (json.loads(f["eco/identity.json"]) for f in (pair, updated))
    assert a["part_number"] != b["part_number"] and a["project_sha256"] != b["project_sha256"]
    assert package.inspect(updated)[1]["design"][-1] == 4.7


@pytest.mark.parametrize("ru", [0, 2.2, 3.3, 4.7, 6.8, 8.2, 10, 12, 15, 18, 22, 33, 47, 68, 100])
def test_every_allowed_pullup_round_trips_with_exact_type(ru):
    selection = [dict(ECO, design=[*ECO["design"][:-1], ru])]
    actual = package.inspect(package.emit(selection))
    assert actual == selection and type(actual[0]["design"][-1]) is type(ru)


@pytest.mark.parametrize(
    "variants",
    [
        [],
        None,
        LEFT,
        (LEFT,),
        [LEFT, ECO, LEFT],
        [ECO, ECO],
        [None],
        [{}],
        [dict(LEFT, extra="pass")],
        [dict(LEFT, station="../eco")],
        [dict(LEFT, station="right")],
        [dict(LEFT, station=False)],
        [dict(LEFT, design=None)],
        [dict(LEFT, design=tuple(LEFT["design"]))],
        [dict(LEFT, design=["TLV7031DBVR", 82, 120, 220, 0])],
        [dict(LEFT, design=["TLV7041DBVR", 82, 120, 220, False])],
        [dict(LEFT, design=["TLV7041DBVR", 82.0, 120, 220, 0])],
        [dict(LEFT, design=["TLV7041DBVR", 83, 120, 220, 0])],
    ],
)
def test_invalid_station_part_and_grid_rejected(variants):
    with pytest.raises(ValueError):
        package.emit(variants)


def test_every_file_is_bound_and_bytes_are_not_coerced():
    files = package.emit([LEFT, ECO])
    for key, content in files.items():
        missing = files.copy()
        del missing[key]
        for altered in (missing, files | {key: content + b" "}, files | {key: bytearray(content)}):
            with pytest.raises(ValueError):
                package.inspect(altered)


@pytest.mark.parametrize(
    "extra",
    [
        "other.py",
        "../project",
        "left/project/../identity.json",
        "left/project/BOM.CSV",
        "eco/identity.json",
        "eco/project/bom.csv",
        "/absolute",
        "left\\project\\bom.csv",
        1,
    ],
)
def test_no_aliases_or_extra_paths(extra):
    with pytest.raises(ValueError):
        package.inspect(package.emit([LEFT]) | {extra: b"unexpected"})


@pytest.mark.parametrize(
    "before,after",
    [
        (b"TLV7041DBVR", b"TLV7031DBVR"),
        (b"2.2k", b"0k"),
        (b"2.2k", b"02.2k"),
        (b"2.2k", b"2.2K"),
        (b"2.2k", b"2.2k\n"),
        (b"2.2k", b"2.7k"),
        (b"2.2k", b"4.7k"),
        (b"2.2k", b"2.200k"),
        (b"2.2k", b"nan"),
        (b"2.2k", b"\xff"),
        (b"R4,", b"R2,"),
        (b"R4,", b"R6,"),
        (b"populate", b"install"),
        (b",1,yes", b",1,no"),
        (b",1,yes", b",2,yes"),
        (b"2.2k", b"x" * 1025),
    ],
)
def test_malformed_or_inconsistent_installed_bom(before, after):
    files = package.emit([ECO])
    path = "eco/project/bom.csv"
    assert before in files[path]
    files[path] = files[path].replace(before, after)
    with pytest.raises(ValueError):
        package.inspect(files)


@pytest.mark.parametrize("entry", ["project/", "identity.json", ""])
def test_station_swap_rejected(entry):
    files = package.emit([LEFT, ECO])
    exchanged = files.copy()
    for key in files:
        if key.startswith(f"left/{entry}"):
            partner = "eco/" + key.removeprefix("left/")
            exchanged[key], exchanged[partner] = files[partner], files[key]
    with pytest.raises(ValueError):
        package.inspect(exchanged)


def test_reject_index_copy_and_omission():
    files = package.emit([LEFT, ECO])
    index = json.loads(files["index.json"])
    index["assemblies"][0] = index["assemblies"][1]
    with pytest.raises(ValueError):
        package.inspect(files | {"index.json": encode(index)})
    without_left = {k: v for k, v in files.items() if not k.startswith("left/")}
    with pytest.raises(ValueError):
        package.inspect(without_left)


@pytest.mark.parametrize("alter", ["id", "board", "bom", "delta"])
def test_recomputed_manifest_cannot_bless_noncanonical_artifacts(alter):
    files = package.emit([ECO])
    index = json.loads(files["index.json"])
    row = index["assemblies"][0]
    if alter == "board":
        files["eco/project/comparator.kicad_pcb"] += b"\n"
    if alter == "bom":
        path = "eco/project/bom.csv"
        files[path] = files[path].replace(b"2.2k", b"4.7k")
    old = row["part_number"]
    row["files_sha256"] = {k: sha(v) for k, v in native(files, "eco").items()}
    row["project_sha256"] = sha(encode(row["files_sha256"]))
    row["part_number"] = "CL-C7-ECO-" + row["project_sha256"][:16].upper()
    if alter == "id":
        row["part_number"] = "CL-C7-LEFT-" + row["project_sha256"][:16].upper()
    ticket = encode({k: row[k] for k in ("part_number", "station", "project_sha256")})
    files["eco/identity.json"] = ticket
    row["identity_sha256"] = sha(ticket)
    files["differences.csv"] = files["differences.csv"].replace(
        old.encode(), row["part_number"].encode()
    )
    if alter == "delta":
        files["differences.csv"] += b"R4,ABSENT\n"
    index["differences_sha256"] = sha(files["differences.csv"])
    files["index.json"] = encode(index)
    check_hashes(files)
    with pytest.raises(ValueError, match="bundle_mismatch"):
        package.inspect(files)
