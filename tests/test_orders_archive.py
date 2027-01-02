"""Archive limits, per-stage counting and delivery protocol."""

from pathlib import Path

import pytest

from copperloop.orders import archive, dashboard, ledger
from copperloop.revision import core

FOLDER = Path(__file__).resolve().parents[1] / "docs/evaluation/v68"


def test_two_fresh_drills_same_results():
    result, data = archive.load(FOLDER)
    assert result == dict(
        orders=4,
        draft_cycles=6,
        submitted_operations=22,
        packages=3,
        exported=2,
        blocked_checks=13,
        native_passes=6,
        projects_checked=9,
        load_checks=18,
        distinct_projects=2,
        model_runs=0,
    )
    view = dashboard.render(result, data)
    assert view.count('class="row"') == 13 and view.count("<section ") == 4 and "http" not in view
    assert data["runs"]["split"]["trials"][1]["phase"] == "review"


@pytest.fixture(scope="module")
def catalog():
    return archive.selection.catalog()


@pytest.mark.parametrize(
    "key",
    ["balance", "duplicate", "missing", "partial", "extra", "metadata", "interruption", "swap"],
)
def test_fabricating_drill_success_is_detected(key, monkeypatch, catalog):
    monkeypatch.setattr(archive.selection, "catalog", lambda: catalog)
    config = archive.pinned(FOLDER)
    data = core._read_record(FOLDER / "measurements.json")
    row = data["runs"]["split"]
    match key:
        case "balance":
            row["total"] -= 1
        case "duplicate":
            row["stages"].append(row["stages"][0])
        case "missing":
            row["blocked"].pop("revoked")
        case "partial":
            row["trials"][1]["phase"] = "draft"
        case "extra":
            data["evidence"]["unexpected"] = {}
        case "metadata":
            row["source"] = "private"
        case "interruption":
            row["interruptions"] = 0
        case "swap":
            old = row["stages"][0]["result"]
            payload = data["evidence"].pop(old)
            payload["stations"]["eco"]["swapped"] = "pass"
            fake = ledger.pin(payload)
            for item in row["stages"]:
                item["result"] = fake
            data["evidence"][fake] = payload
    with pytest.raises(ValueError):
        archive.audit(data, config)


def test_synthetic_failure_retains_explanation():
    with pytest.raises(ValueError, match="expected_refusal"):
        archive.study.refusal("missing", lambda: True)
