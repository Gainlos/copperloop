from pathlib import Path

import pytest

from copperloop.blind.workorder import parse
from copperloop.extension import audit
from copperloop.studio import verification

AR = Path(__file__).resolve().parents[1] / "docs/evaluation/v43"


def test_approval_not_conflated_with_official_acceptance():
    data = verification.load(AR)
    assert data == dict(
        exercises=8,
        model_calls=0,
        calls=79,
        matches=17,
        submissions_passed=6,
        restored=2,
        actions=dict(blocked=3, adopted=2, rejected=1, stale_draft=1, expired=1),
    )
    details = parse((AR / "summary.json").read_bytes())["cases"]
    assert details["partial"]["self_test"] == "incomplete"
    assert details["partial"]["grades"] == dict(submitted="pass", delivered="electrical_failure")
    assert details["broken"]["self_test"] == "clean"
    assert details["broken"]["grades"]["submitted"] == "physical_failure"
    assert details["repair"]["grades"]["restored"] == "electrical_failure"
    assert details["create"]["grades"]["restored"] == "invalid_delivery"
    assert set(details["drift"]["grades"]) == {"submitted"}


@pytest.fixture(scope="module")
def reference():
    return audit.load(AR.parent / "v42")[1]


@pytest.mark.parametrize(
    "key,path,value",
    [
        ("repair", "approval", "a" * 64),
        ("repair", "decision.export_sha256", "1" * 64),
        ("create", "reversion.reverted", 1),
        ("create", "events", []),
        ("decline", "decision.status", "adopted"),
        ("timeout", "decision.decided", 1),
        ("partial", "grades.submitted.status", "electrical_failure"),
        ("broken", "grades.submitted.status", "pass"),
        ("wrong", "terminal", "adopted"),
        ("drift", "decision", {}),
        ("wrong", "review.after.status", "clean"),
        ("decline", "review.context.official_grade", True),
        ("partial", "review.blockers", []),
    ],
)
def test_tamper_rejected_even_on_redigested_proposal(reference, key, path, value):
    item = parse((AR / "measurements.json").read_bytes())["cases"][key]
    fields = path.split(".")
    obj = item
    for field in fields[:-1]:
        obj = obj[field]
    obj[fields[-1]] = value
    if fields[0] == "review":
        item["approval"] = verification.hashed(item["review"])
    with pytest.raises(ValueError):
        verification.inspect_case(key, item, reference)
