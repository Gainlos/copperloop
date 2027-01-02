import json
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.functional.fixture import InvalidArtifact
from copperloop.indicator import boundary, patch
from copperloop.replacement.spec import BASES
from copperloop.suite.audit import read

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/evaluation/v26/controls"


def test_same_files_and_branch_behavior():
    assert main(["suite", "check-boundary", str(ARCHIVE)]) == 0
    summary = boundary.check(ARCHIVE)
    assert summary["prior"] == dict(false_rejects=5, false_accepts=0)
    assert summary["revised"] == dict(false_rejects=0, false_accepts=0)
    assert summary["native_passes"] == summary["allowed"] == 21
    assert summary["probes"] == 399
    assert len({r["submitted_sha256"] for r in summary["trials"]}) == 30


@pytest.mark.parametrize("x", [1, 1.000001, 16.5, 106.76, 218.52, 399])
@pytest.mark.parametrize("heading", [(1, 0), (0, 1), (1, 1)])
def test_inclusive_integer_boundary_at_different_origins(x, heading):
    proposal = deepcopy(BASES["L02"]["patch"])
    for delta, legal in ((9999, False), (10000, True), (10001, True)):
        endpoint = [round(x + v * delta / 1e6, 6) for v in heading]
        proposal["paths"] = [[[x, x], endpoint], [], []]
        if legal:
            patch.validate(proposal)
        else:
            with pytest.raises(InvalidArtifact, match="direction"):
                patch.validate(proposal)


def test_raw_excess_precision_cannot_disappear_in_float_parse(tmp_path):
    data = deepcopy(BASES["L01"]["patch"])
    path = tmp_path / "patch.json"
    raw = json.dumps(data)
    assert "115.57" in raw
    path.write_text(raw.replace("115.57", "115.5700000000000000000001"))
    with pytest.raises(InvalidArtifact, match="coordinate_precision"):
        patch.read(path)
    path.write_text(raw.replace("115.57", "1.155700000e2"))
    assert patch.read(path)[0] == data


def test_exact_inclusive_length_and_direction():
    data = deepcopy(BASES["L01"]["patch"])
    data["paths"] = [[[1, 1], [43, 1]], [], []]
    patch.validate(data)
    data["paths"][0][1][0] += 0.000001
    with pytest.raises(InvalidArtifact, match="copper_budget"):
        patch.validate(data)
    data["paths"] = [[[1, 1], [30, 30]], [], []]
    patch.validate(data)
    data["paths"][0][1] = [31, 31]
    with pytest.raises(InvalidArtifact, match="copper_budget"):
        patch.validate(data)
    data["paths"][0][1] = [30, 30.000001]
    with pytest.raises(InvalidArtifact, match="direction"):
        patch.validate(data)


def test_reject_stale_or_missing_observations():
    data = read(ARCHIVE / "evidence.json")
    initial = boundary.original(ARCHIVE / "initial.json")
    for edit in ({"current": "direction"}, {"submitted_sha256": "b" * 64}):
        with pytest.raises(ValueError):
            boundary.summarize(initial, [data[0] | edit, *data[1:]])
    assert not boundary.summarize(initial, [data[0] | dict(native=None), *data[1:]])["accepted"]
    with pytest.raises(ValueError):
        boundary.summarize(initial, data[:-1])
