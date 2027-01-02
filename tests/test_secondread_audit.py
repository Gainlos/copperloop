from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.blind.workorder import parse
from copperloop.secondread import artifacts, audit, study

P = Path("docs/evaluation/v53")


def test_independent_calibration_cannot_be_claimed_after_any_false_rejection():
    result = audit.load(P)
    totals = result["totals"]
    assert totals["cases"] == 24
    assert totals["orders"] == 4 and totals["projects"] == 3
    assert totals["equivalents"] == totals["defects"] == 12
    assert totals["by_reader"]["reader"]["false_reject"] == 12
    assert not totals["calibrated"]
    for name, row in result["rows"].items():
        if name.endswith("_ok"):
            assert not row["confirmed"]
            assert "unaccounted_symbol" in row["readings"]["reader"]["reasons"]


@pytest.fixture(scope="module")
def measured():
    return parse((P / "measurements.json").read_bytes())


def test_dispatch_is_independent_of_dictionary_order(measured):
    key = measured["key"]
    order = measured["inputs"]["order"]
    assert order == study.dispatch(measured["inputs"]["nonce"], dict(reversed(key.items())))
    with pytest.raises(ValueError, match="repeat_dispatch"):
        audit.compare(P, measured, measured)


@pytest.mark.parametrize(
    "attack",
    [
        "wrong_id",
        "drop",
        "duplicate",
        "wrong_reader",
        "wrong_label",
        "static_pass",
        "fake_physical",
        "legacy",
        "spice",
        "resistance",
        "alias",
    ],
)
def test_evidence_cannot_change_without_detection(measured, attack):
    data = deepcopy(measured)
    records = data["records"]
    ok = next(
        q["observed"]
        for q in records
        if q["reader"] == "native" and q["observed"]["status"] == "pass"
    )
    if attack == "wrong_id":
        records[0]["submitted"] = "f" * 64
    elif attack == "drop":
        records.pop()
    elif attack == "duplicate":
        records[1] = records[0]
    elif attack == "wrong_reader":
        records[1]["reader"] = "native"
    elif attack == "wrong_label":
        key = data["key"]
        first, second = list(key)[:2]
        key[first], key[second] = key[second], key[first]
    elif attack == "static_pass":
        records[1]["observed"].update(status="pass", passed=True)
    elif attack == "fake_physical":
        ok["checks"]["population"] = False
    elif attack == "legacy":
        ok["changed"].append("R1")
    elif attack == "spice":
        ok["spice"]["status"] = "fake"
    elif attack == "resistance":
        ok["channels"][0]["series_k"] = 2200
    else:
        data["key"]["CTL01-cc/uuid_bad"] = data["key"]["CTL01-cc/uuid_ok"]
    with pytest.raises(ValueError):
        audit.inspect(P, data)


@pytest.mark.parametrize(
    "result,expected",
    [
        (dict(decision="fail", reasons=["legacy"]), "wrong_reason"),
        (dict(decision="pass", reasons=[]), "false_accept"),
        (dict(decision="unresolved", reasons=["timeout"]), "unresolved"),
        (dict(decision="fail", reasons=["population"]), "correct_reject"),
    ],
)
def test_wrong_reason_and_timeout_are_not_detections(result, expected):
    assert audit.classify("CTL01-cc/order_bad", "native", result) == expected


def test_assembly_reader_binds_columns_not_order():
    head = b"quantity,reference,footprint,value,populate\n"
    row = b"1,R1,R0603,100k,yes\n"
    assert artifacts.procurement(head + row)["R1"]["value"] == "100k"
    for data in (
        head + row + row,
        head + row[:-3] + b",no,yes\n",
        head.replace(b"value", b"quantity") + row,
    ):
        with pytest.raises(ValueError):
            artifacts.procurement(data)


@pytest.mark.parametrize(
    "pieces,ok",
    [
        ([((0, 0), (2, 0))], True),
        ([((2, 0), (1, 0)), ((0, 0), (1, 0))], True),
        ([((0, 0), (1, 0)), ((1.000001, 0), (2, 0))], False),
        ([((0, 0), (2, 0)), ((0, 0), (1, 0))], False),
        ([((0, 0), (2, 0)), ((0, 0), (0, 0))], False),
        ([((0, 0), (1, 0.01)), ((1, 0.01), (2, 0))], False),
    ],
)
def test_same_copper_requires_both_equal_coverage_and_no_extra_length(pieces, ok):
    assert artifacts.stroke(pieces, [((0, 0), (2, 0))]) is ok


@pytest.mark.parametrize(
    "bad",
    [
        [((0, 0), (1, 1)), ((2, 2), (3, 3))],
        [((0, 0), (1, 1)), ((1, 1), (0, 0))],
        [((0, 0), (1, 1)), ((1, 1), (1, 2)), ((1, 1), (1, 3))],
        [((0, 0), (1, 1)), ((0, 0), (0, 0))],
    ],
)
def test_branched_or_disconnected_lead_is_rejected(bad):
    with pytest.raises(ValueError):
        artifacts.follow(bad, (0, 0), 7)
