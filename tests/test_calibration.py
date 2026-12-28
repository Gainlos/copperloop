"""Generation, admission, solver budget and answer separation."""

import json
import shutil
from dataclasses import replace
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.placement import calibration as cal
from copperloop.placement.board import read_board
from copperloop.placement.dataset import Link, Plan
from copperloop.placement.fixtures import HOLDOUT
from copperloop.placement.generate import LocalTask, generate
from copperloop.placement.trade import brief, evaluate, scales
from copperloop.real.sources import DEFAULT_CACHE, PLACEMENT_SOURCES

DOCS = Path(__file__).resolve().parents[1] / "docs/calibration"
DATA = json.loads((DOCS / "summary.json").read_bytes())


@pytest.mark.parametrize("n,level", list(enumerate(["hard", "hard", "medium", "easy", "easy"])))
def test_fixed_difficulty(n, level):
    assert cal.difficulty([{"passed": i < n} for i in range(4)]) == level
    with pytest.raises(ValueError):
        cal.difficulty([])


def test_archive_recomputes_and_public_files_do_not_contain_answers():
    cases = DATA["cases"]
    assert DATA["statistics"] == cal.compute(cases)
    assert DATA["statistics"]["generated"]["levels"] == dict(easy=7, medium=4, hard=3)
    assert DATA["protocol"]["boards"] == ["rp2040", "orbit"]
    assert DATA["protocol"]["sources"] == {
        b: PLACEMENT_SOURCES[b] for b in DATA["protocol"]["boards"]
    }
    ids = {p.stem for p in (DOCS / "tasks").glob("*.json")}
    assert ids == {c["id"] for c in cases if c["status"] == "accepted"}
    for c in cases:
        if c["id"] not in ids:
            assert c["difficulty"] is c["witness"] is None
            assert not c["local"] and not c["transfer"]
            if c["status"] == "unverified":
                assert not any(r["passed"] for r in c["controls"])
            else:
                assert c["initial"]["passed"]
            continue
        t = c["task"]
        key = c["id"]
        task = HOLDOUT.get(key)
        if not task:
            task = LocalTask(**dict(t, links=tuple(Link(**item) for item in t["links"])))
        doc = json.loads((DOCS / "tasks" / (key + ".json")).read_bytes())
        assert set(doc) == {
            "id",
            "board",
            "seed",
            "commit",
            "dataset",
            "prompt",
            "start",
            "observation",
        }
        assert doc["observation"]["trade"] == brief(task)
        assert doc["start"] == c["initial"]["plan"] and not c["initial"]["passed"]
        assert len(c["controls"]) == 7
        best = max(c["controls"], key=lambda r: r["score"])
        assert c["witness"]["passed"] and c["witness"]["plan"] == best["plan"]
        assert c["difficulty"] == cal.difficulty(c["local"])
        assert len(c["transfer"]) == len(c["local"]) == 4
        assert c["recipes"] == cal.recipes(task)
        for r in [c["initial"], *c["controls"], c["witness"], *c["local"], *c["transfer"]]:
            Plan.model_validate(r["plan"]).check(task)
            score = evaluate(
                dict(raw=r["raw"]), task.profile, all(r["checks"].values()), scales(task)
            )["scores"][task.profile]
            assert score == r["score"] and r["passed"] == (score >= 75)


def test_invalid_arguments(tmp_path):
    cmd = ["place", "calibrate", "--out", str(tmp_path)]
    for args in (
        ["--seed", "-1"],
        ["--limit", "11"],
        ["--board", "orbit", "--board", "orbit"],
        ["--replay", "missing", "--limit", "2"],
    ):
        assert main(cmd + args) != 0
    assert main(["place", "solve", "missing", "--dsh"]) != 0


def test_same_seed_same_pairs_and_protected_scoring(tmp_path):
    if (
        not shutil.which("kicad-cli")
        or not (DEFAULT_CACHE / "rp2040" / PLACEMENT_SOURCES["rp2040"]["commit"]).exists()
    ):
        pytest.skip("Requires KiCad and RP2040 project")
    doc = json.loads((DOCS / "tasks/RP2040-02C.json").read_bytes())
    problem = cal.load_public(tmp_path, DEFAULT_CACHE, doc)
    source = read_board(tmp_path / "unrouted.kicad_pcb")
    first = list(generate(source, "rp2040", 61, 3))
    assert first == list(generate(source, "rp2040", 61, 3))
    assert first[2] == problem.task
    assert first[2].start != list(generate(source, "rp2040", 62, 3))[2].start
    for a, b in zip(first[::2], first[1::2], strict=True):
        assert replace(a, id=b.id, title=b.title, prompt=b.prompt, profile=b.profile) == b
        assert set(a.groups[0]).isdisjoint(a.groups[1])
    sample = next(c for c in DATA["cases"] if c["id"] == doc["id"])
    row = problem.submit(tmp_path / "submission", Plan.model_validate(sample["witness"]["plan"]))
    assert row["passed"] and row["score"] == sample["witness"]["score"]
    doc["observation"]["trade"]["target"] = 0
    altered = tmp_path / "edited.json"
    altered.write_text(json.dumps(doc))
    assert main(["place", "solve", str(altered), "--out", str(tmp_path)]) != 0
