import math
import random
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.design.render import position
from copperloop.design.trace import repeated_mm
from copperloop.suite import audit, mutations, review

ARCHIVE = Path(__file__).resolve().parents[1] / "docs/evaluation/v22/controls"


def segment(p, q, layer="F.Cu"):
    return "VIN", layer, (p, q), 0.4


@pytest.mark.parametrize(
    "lines,amount",
    [
        ([segment((2, 0), (0, 0)), segment((2, 0), (4, 0))], 0),
        ([segment((1, 1), (5, 5)), segment((4, 4), (2, 2))], math.sqrt(8)),
        ([segment((1, 5), (5, 1)), segment((4, 2), (2, 4))], math.sqrt(8)),
        ([segment((0, 4), (0, 8)), segment((0, 6), (0, 0))], 2),
        ([segment((0, 4), (0, 8)), segment((0, 6), (0, 0), "B.Cu")], 0),
        ([segment((0, 4), (0, 8)), segment((0, 6), (4, 6))], 0),
        ([segment((0, 4), (0, 8)), segment((0.000001, 6), (0.000001, 0))], 0),
        ([segment((0, 0), (4, 4)), segment((0, 4), (4, 0))], 0),
        ([segment((0, 0), (4, 0)), segment((2, 0), (1, 0)), segment((1, 0), (3, 0))], 3),
    ],
)
def test_excess_length(lines, amount):
    assert repeated_mm(lines) == pytest.approx(amount, abs=1e-6)


def test_random_horizontal_vertical_diagonal_splits():
    rnd = random.Random(733)
    for _ in range(100):
        segments = []
        lines = []
        for _ in range(64):
            x, y = rnd.randint(5, 10), rnd.randint(5, 10)
            layer = rnd.choice(["F.Cu", "B.Cu"])
            a, b = rnd.choice([(1, 0), (0, 1), (1, 1), (1, -1)])
            n = rnd.choice((-3, -2, -1, 1, 2, 3))
            p, q = (x, y), (x + a * n, y + b * n)
            lines.append(dict(points=[p, q], layer=layer))
            segments.append(segment(position(p), position(q), layer))
        assert repeated_mm(segments) == review.repeat_on_grid(lines)


def test_same_submissions_and_grader_evidence():
    result = review.check(ARCHIVE)
    assert main(["suite", "check-review", str(ARCHIVE)]) == 0
    assert result["comparisons"] == result["hash_matches"] == 65
    assert result["before"]["false_rejects"] == result["after"]["false_rejects"] == 0
    assert result["before"]["false_accepts"] == 5 and result["after"]["false_accepts"] == 0
    assert result["flips_by_variant"] == dict(retrace=5)
    assert result["accepted"]
    rows = result["trials"]
    assert all(t["repeated_mm"] == 5.08 for t in rows if t["arm"] == "retrace")
    assert all(not t["repeated_mm"] for t in rows if t["expected"])


def test_modified_reference_or_saved_artifact_is_detected():
    data = audit.read(ARCHIVE / "evidence.json")
    data["evidence"][0]["updated_saved_sha256"] = "f" * 64
    with pytest.raises(ValueError, match="Changed saved"):
        review.summary(data)
    data["seeds"]["D01"]["tracks"].reverse()
    with pytest.raises(ValueError, match="positive control"):
        mutations.expand(data["seeds"])
