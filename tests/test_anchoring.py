from copy import deepcopy
from pathlib import Path

import pytest
from test_concordance_grounded import DEFINITION, INSTANCE, JOB, PATHS, model

from copperloop.anchoring import audit, contact
from copperloop.blind.workorder import parse
from copperloop.concordance import grounded

P = Path("docs/evaluation/v57")


def prior_marker():
    """An unchanged schematic-only power mark has no corresponding PCB terminal."""
    before, after = model()
    mark = (
        INSTANCE.replace("10 12", "25 25")
        .replace("#PWR0101", "#PWR0102")
        .replace("000000000001", "000000000002")
    )
    sch = before["test.sch"].decode().replace("(lib_symbols ", "(lib_symbols " + DEFINITION)
    before["test.sch"] = (sch[:-1] + mark + ")").encode()
    after["test.sch"] = after["test.sch"][:-1] + mark.encode() + b")"
    return before, after


def test_schematic_only_marker_is_not_a_new_contact():
    a, b = prior_marker()
    assert "ground_dangling" in grounded.judge(a, b, PATHS, JOB)["issues"]
    assert contact.judge(a, b, PATHS, JOB)["passed"] is True


@pytest.mark.parametrize(
    "pattern,change,code",
    [
        (b"10 12 0", b"13 15 0", "ground_dangling"),
        (b"10 12 0", b"25 25 0", "ground_overlap"),
        (b"25 25 0", b"26 25 0", "ground_removed"),
    ],
)
def test_old_marker_does_not_excuse_new_or_changed_markers(pattern, change, code):
    before, after = prior_marker()
    marker = INSTANCE.encode()
    if pattern == b"25 25 0":
        after["test.sch"] = after["test.sch"].replace(pattern, change)
    else:
        after["test.sch"] = after["test.sch"].replace(marker, marker.replace(pattern, change))
    result = contact.judge(before, after, PATHS, JOB)
    assert result["passed"] is False and code in result["issues"]


@pytest.mark.parametrize(
    "old,new",
    [
        ([(1, 1)], []),
        ([], [(2, 3), (2, 3)]),
        ([(1, 1)], [(1, 1), (1, 1)]),
        ([(2, 2), (3, 3)], [(3, 3), (4, 4)]),
    ],
)
def test_no_stolen_ground_marker(old, new):
    with pytest.raises(contact.base.Rejected):
        contact.new_contacts(old, new)


def test_paired_contact_study():
    result = audit.load(P)
    totals = result["totals"]
    assert totals["confirmed"] == totals["stable"] == totals["unchanged_other_checks"] == 32
    assert totals["prior_confirmed"] == 16 and not totals["regressions"]
    assert totals["by_result"] == {"correct_reject": 20, "correct_accept": 12}
    assert totals["projects"] == 3 and totals["fresh_native"] == totals["model_calls"] == 0


def test_repeat_has_distinct_assignments_and_unchanged_other_evidence():
    old = parse((P.parent / "v56/measurements.json").read_bytes())
    data = parse((P / "measurements.json").read_bytes())
    changed = deepcopy(data)
    row = next(r for r in changed["records"] if r["observed"]["passed"])
    row["observed"]["channels"][0]["series_k"] += 1
    result = audit.inspect(P, changed, old)
    assert sum(not v["unchanged"] for v in result.values()) == 1
    with pytest.raises(ValueError, match="repeated_batch"):
        audit.compare(P, data, data)
