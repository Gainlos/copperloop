"""Adversarial checks for program execution, experiment identity and result accounting."""

import json
from copy import deepcopy
from itertools import product
from pathlib import Path

import pytest

from copperloop.revision import core
from copperloop.sampling import archive, contract, delivery, participant, review, study

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation/v61"


@pytest.fixture(scope="module")
def data():
    return core._read_record(ROOT / "measurements.json")


def test_domain():
    for clock in product(contract.WAITS, contract.WINDOWS, contract.READS):
        raw = participant.encode(contract.CUTS, clock).encode()
        r = contract.read(raw, 112)
        assert r["tested"] == 1024 and r["max_steps"] == 9 and r["timing"] == list(clock)
        assert (r["status"] == "pass") == (contract.duration(clock) <= 112)
    assert (
        contract.read(participant.encode(contract.CUTS, (24, 40, 2)).encode(), 96)["status"]
        == "deadline"
    )


def test_reject_programs():
    original = bytes.fromhex(participant.encode(contract.CUTS, contract.INITIAL))
    ret = original[-4:]
    # Shift first boundary by one ADC count. Add a timing bit only on ADC 1023.
    changed = participant.encode((0.146, *contract.CUTS[1:]), contract.INITIAL)
    tail = [
        (1023 << 20) | (10 << 15) | (3 << 12) | (28 << 7) | 0x13,
        (1 << 20) | (28 << 15) | (4 << 12) | (28 << 7) | 0x13,
        (3 << 20) | (28 << 15) | (1 << 12) | (28 << 7) | 0x13,
    ]
    adaptive = (
        b"".join(x.to_bytes(4, "little") for x in tail)
        + original[:-4]
        + (28 << 20 | 10 << 15 | 10 << 7 | 0x33).to_bytes(4, "little")
        + ret
    )
    for raw, reason in [
        ("", "invalid_firmware_hex"),
        ("00000000", "unsupported_instruction"),
        ("6f000000" + ret.hex(), "instruction_budget"),
        (changed, "wrong_code"),
        (adaptive.hex(), "adaptive_clock"),
        (participant.encode(contract.CUTS, (32, 32, 1)), "forbidden_clock"),
        (participant.encode(contract.CUTS, (40, 32, 4)), "reserved_bits"),
    ]:
        assert contract.read(raw.encode(), 112) == dict(status="invalid_firmware", issue=reason)


def test_budget():
    q = study.question("S3/joint")
    q["spec"]["budget"] = 500
    answer = participant.solve_input(q)
    assert answer["status"] == "budget" and answer["work"]["used"] == 0
    assert "firmware" not in answer


def test_unmodified_and_export(tmp_path, data):
    out = tmp_path / "pair"
    record = delivery.build("S3", "joint", out)
    plan, pin = delivery.open_pair(out)
    assert record["fingerprint"] == pin and record["controller"]["timing"] == [24, 40, 2]
    assert all(data["decisions"]["S3/joint"]["submission"][k] == v for k, v in plan.items())
    custom = tmp_path / "input.json"
    custom.write_text(json.dumps(plan))
    assert delivery.build("S3", "joint", tmp_path / "again", custom) == record
    with pytest.raises(ValueError):
        delivery.build("S3", "clock", tmp_path / "bad")
    assert not (tmp_path / "bad").exists()
    with pytest.raises(ValueError):
        delivery.build("S3", "joint", out)
    rom = out / "B" / contract.ROM
    old = rom.read_bytes()
    rom.write_bytes(b"00000000")
    with pytest.raises(ValueError, match="assembly_drift"):
        delivery.open_pair(out)
    rom.write_bytes(old)
    (out / "extra.txt").touch()
    with pytest.raises(ValueError, match="assembly_drift"):
        delivery.open_pair(out)


@pytest.mark.parametrize("field", ["sites", "design", "firmware", "other"])
def test_declared_format(field):
    plan = dict(design=list(contract.BASE[0]), sites=[8, 1], firmware="00")
    plan[field] = {
        "sites": [8, True],
        "design": ["isolated", 39.0, 82, 56, 100],
        "firmware": "z" * 1025,
        "other": 1,
    }[field]
    with pytest.raises(ValueError):
        delivery.make(plan)


def test_deliberate_rom_replacement_requires_remeasurement(data):
    ident = data["assignments"]["S3/joint"]["B"]
    r = data["grades"][ident]
    plan = data["decisions"]["S3/joint"]["submission"]
    files = study.emit(plan, "B")
    review.grade("S3/B", files, r)
    files[contract.ROM] = participant.encode(contract.CUTS, contract.INITIAL).encode()
    with pytest.raises(ValueError, match="delivery"):
        review.grade("S3/B", files, r)


@pytest.mark.parametrize(
    "key",
    [
        "status",
        "samples",
        "clock",
        "readout",
        "case",
        "trials",
        "score",
        "static",
        "site",
        "missing",
    ],
)
def test_tampered_proof(data, key):
    row = "S3/keep"
    r = deepcopy(data["grades"][data["assignments"][row]["B"]])
    files = study.emit(data["decisions"][row]["submission"], "B")
    m = r["measurement"]
    match key:
        case "status":
            r["status"] = "pass"
        case "samples":
            m["witnesses"]["margin"]["samples"][0][1] += 0.02
        case "clock":
            r["controller"]["timing"][1] = 40
        case "readout":
            r["simulation"]["measurements"][0]["samples"][0][0] = 0.3
        case "case":
            m["witnesses"]["error"]["corner"]["id"] = "c0000"
        case "trials":
            m["trials"] = 32768
        case "score":
            m["max_error"] = 0.0
        case "static":
            r["static"]["submitted"] = "b" * 64
        case "site":
            r["static"]["physical"]["site"] = 10
        case "missing":
            r["simulation"]["observations"].pop()
    with pytest.raises(ValueError):
        review.grade("S3/B", files, r)


def test_drop_negative_or_insert_extra(data):
    for k in ("S3/joint", "S4/keep"):
        bad = dict(data, decisions=dict(data["decisions"]))
        del bad["decisions"][k]
        with pytest.raises(ValueError):
            review.inspect(ROOT, bad)
    row = deepcopy(data["decisions"]["S2/joint"])
    row["queries"].append({"role": "private"})
    with pytest.raises(ValueError):
        review.guest("S2/joint", row)


def test_exhaustion():
    r = archive.explore(ROOT)
    assert r["candidate_boards"] == 28 and r["unique_combinations"] == 924
    assert r["constant"]["maximum"] == 4
    values = [
        tuple(row[k]["passed"] for k in ("keep", "firmware", "hardware", "both"))
        for row in r["contrasts"].values()
    ]
    assert values == [
        (1, 1, 27, 27),
        (0, 1, 0, 27),
        (0, 0, 9, 0),
        (0, 0, 0, 9),
        (0, 0, 0, 0),
        (0, 0, 0, 8),
    ]


def test_full_replay():
    report = archive.load(ROOT)
    total = report["totals"]
    assert total["calibrated"] and total["native_per_batch"] == [20, 20]
    assert total["starts"] == 6 and total["repair_starts"] == 4 and total["fixtures"] == 5
    assert [total["arms"][k]["passed"] for k in study.MODES] == [0, 1, 1, 4]
    assert total["withheld"] == []
    for k, row in report["rows"].items():
        assert row["credited"]
        if "states" in row:
            assert row["max_abs_error"] <= 2e-6
            assert (max(row["errors"].values()) <= contract.ERROR) == (row["status"] == "pass")
            assert row["duration_us"] <= contract.ORDERS[k.split("/")[0]][1]
