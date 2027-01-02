"""All scripted outcomes must follow from the earlier board and probe evidence."""

from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.adoption import archive
from copperloop.revision import core

P = Path(__file__).resolve().parents[1] / "docs/evaluation/v65"


@pytest.fixture(scope="module")
def batch():
    return core._read_record(P / "measurements.json")


def test_reconstructed_study():
    data = archive.load(P)
    assert data["totals"] == dict(
        per_batch=True,
        batches=2,
        identical=True,
        cases=12,
        retained=1,
        adopted=3,
        restored=3,
        rejected=1,
        expired=1,
        blocked=2,
        invalid_package=2,
        stale_or_wrong_approval=2,
        inspections=18,
        native_boards=26,
        fixture_checks=34,
        incorrect_adoptions=0,
        model_calls=0,
    )
    rows = data["results"]
    assert rows["timing"]["stage"]["changes"] == dict(project_files=[], fixture_changed=True)
    assert (
        rows["resistors"]["stage"]["evidence"]["start"]
        == rows["resistors"]["stage"]["evidence"]["proposed"]
    )
    assert rows["resistors"]["stage"]["changes"]["fixture_changed"]
    assert rows["combined"]["stage"]["evidence"]["active"] == 1
    assert rows["overedit"]["stage"]["evidence"]["after"]["status"] == "pass"
    assert rows["overedit"]["stage"]["evidence"]["issues"] == ["unnecessary_change"]
    for k in archive.ADOPT:
        row = rows[k]
        assert row["restore"]["export_sha256"] == row["original"] != row["candidate"]
        assert row["decision"]["export_sha256"] == row["candidate"]
        assert len(row["native"]) == 2 and row["native"][0] == row["native"][1]
    assert rows["later_program"]["native"][0] != rows["later_program"]["native"][1]
    assert rows["other_channel"]["native"] == []


def test_independent_pairs(batch):
    altered = deepcopy(batch)
    del altered["results"]["overedit"]
    with pytest.raises(ValueError, match="disputed_session"):
        archive.compare(P, batch, altered)
    with pytest.raises(ValueError, match="scope"):
        archive.compare(P, altered, altered)


@pytest.mark.parametrize(
    "case,path,bad",
    [
        ("timing", "decision.status", "expired"),
        ("timing", "stage.changes.fixture_changed", False),
        ("resistors", "stage.evidence.scope.changes", []),
        ("combined", "stage.evidence.active", 0),
        ("combined", "stage.evidence.before.max_error", 0),
        ("combined", "stage.evidence.after.max_kick", 0),
        ("combined", "stage.evidence.after.simulations", 1),
        ("combined", "restore.export_sha256", "2" * 64),
        ("decline", "decision.selected", "candidate"),
        ("expire", "decision.status", "adopted"),
        ("retain", "stage.status", "pending"),
        ("infeasible", "stage.evidence.eligible", True),
        ("overedit", "stage.evidence.issues", []),
        ("other_channel", "export_present", True),
        ("cross_ticket", "order", "CTL01-pull-3"),
        ("later_program", "native", []),
        ("wrong_receipt", "issue", "stale_review"),
        ("wrong_receipt", "original", "7" * 64),
        ("wrong_receipt", "candidate", "4" * 64),
    ],
)
def test_mutation(batch, case, path, bad):
    record = deepcopy(batch)
    target = record["results"][case]
    parts = path.split(".")
    for k in parts[:-1]:
        target = target[k]
    target[parts[-1]] = bad
    with pytest.raises(ValueError):
        archive.compare(P, record, record)
