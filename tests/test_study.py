"""Block balance, scoring integrity, negative transfer and model-free study paths."""

import asyncio
import json
from collections import Counter
from copy import deepcopy
from itertools import permutations
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

from copperloop.cli import main
from copperloop.placement import study
from copperloop.placement.dataset import TRADE
from copperloop.placement.memory import LIVE
from copperloop.placement.study_stats import analyze, contrast, summary
from copperloop.placement.study_verify import validate
from copperloop.placement.transfer import import_plans

DOCS = Path(__file__).parents[1] / "docs" / "study"
HISTORY = DOCS.parent / "tradeoffs" / "summary.json"


@pytest.fixture(scope="module")
def data():
    return json.loads((DOCS / "summary.json").read_bytes())


def test_frozen_schedule_and_pool(data):
    plan = json.loads((DOCS / "protocol.json").read_bytes())
    assert data["protocol"] == plan
    version, seeds = import_plans(HISTORY, TRADE)
    assert plan == study.protocol(TRADE, 6, version, "deepseek:deepseek-flash")
    rebuilt, rows = validate(data)
    assert seeds == rebuilt
    assert all(len(group) == 18 for group in rows.values())


@pytest.mark.parametrize("n", study.REPEATS)
def test_order_balance(n):
    for k in TRADE:
        seq = list(study.schedule(k, n))
        assert len(seq) == 3 * n
        assert Counter(tuple(mode for j, _, mode in seq if j == i) for i in range(1, n + 1)) == {
            perm: n // 6 for perm in permutations(LIVE)
        }


def test_preview_is_free(monkeypatch, capsys, tmp_path):
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected model or board access")

    monkeypatch.setattr(study, "collect", forbidden)
    prefix = ["place", "study", "--history", str(HISTORY), "--out", str(tmp_path)]
    assert main(prefix) == 0
    assert "72 model trials" in capsys.readouterr().out
    assert main([*prefix, "--case", "P10", "--case", "P10"]) == 0
    assert "18 model trials" in capsys.readouterr().out
    assert main([*prefix, "--dsh"]) == 2
    assert main([*prefix, "--model", "example"]) == 2
    assert not list(tmp_path.iterdir())


def test_offline_statistics_match_published_archive(tmp_path, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Analyze must not contact the model or KiCad")

    monkeypatch.setattr(study, "collect", forbidden)
    assert main(["place", "analyze", str(DOCS / "summary.json"), "--out", str(tmp_path)]) == 0
    root = next(tmp_path.iterdir())
    actual = json.loads((root / "statistics.json").read_bytes())
    assert actual == json.loads((DOCS / "statistics.json").read_bytes())
    assert "__DATA__" not in (root / "index.html").read_text(encoding="utf-8")
    assert actual["screened"] == {"P10": 1, "P11": 0, "P12": 0, "P13": 1}
    g = actual["groups"]["all"]
    assert [m["passed"] for m in g["modes"].values()] == [22, 13, 21]
    assert [m["tokens"] for m in g["modes"].values()] == [246764, 368870, 254711]
    assert [m["within_variance"] for m in g["modes"].values()] == [24.9567, 23.5298, 9.472]
    assert g["pairs"]["full_vs_empty"]["loss_given_pass_pct"] == 50
    assert g["pairs"]["full_vs_empty"]["delta"]["pass_pp"]["mean"] == -37.5
    for group in actual["groups"].values():
        for p in group["pairs"].values():
            assert p["n"] == sum(p[k] for k in ("gains", "losses", "both_pass", "both_fail"))


def sample(key, score):
    return dict(
        case=key,
        score=score,
        passed=score >= 75,
        attempts=[],
        error=None,
        usage=dict(input_tokens=20, output_tokens=3, elapsed_seconds=0.6),
    )


def test_constant_paired_deltas_and_variance():
    # Baselines vary by task. Pooling raw scores would incorrectly give a nonzero variance.
    first = [[sample("a", 50), sample("a", 55)]] * 2
    second = [[sample("b", 40), sample("b", 45)]] * 2
    rows = [b[0] for b in first + second]
    assert summary(rows)["within_variance"] == 0
    stats = contrast([first, second], 0, 1, np.array([[0, 0, 3, 3], [1, 1, 2, 2]]))
    assert stats["delta"]["score"] == dict(mean=5, ci95=[5, 5])
    assert stats["loss_given_pass_pct"] is None
    assert stats["both_fail"] == 4


def test_gain_loss_asymmetry_and_task_stratification(data):
    stats = analyze(data)
    groups = stats["groups"]
    pair = groups["all"]["pairs"]["full_vs_empty"]
    assert (pair["gains"], pair["losses"]) == (2, 11)
    assert groups["empty"]["pairs"]["full_vs_empty"]["losses"] == 11
    assert groups["eligible"]["pairs"]["full_vs_empty"]["losses"] == 0
    assert groups["P13"]["modes"]["agent_screened"]["within_variance"] == 0
    assert groups["P13"]["pairs"]["screened_vs_full"]["gain_given_fail_pct"] is None
    # A paired interval cannot gain more than the tasks with observed gains allow.
    assert pair["delta"]["pass_pp"]["ci95"] == [-50.0, -25.0]


@pytest.mark.parametrize(
    "field",
    [
        "repeat",
        "mode",
        "position",
        "case",
        "score",
        "passed",
        "selected",
        "usage",
        "attempt",
        "audit",
        "protocol",
        "missing",
        "duplicate",
        "raw",
        "decision",
        "unknown_candidate",
        "dup_marker",
    ],
)
def test_invalid_evidence(data, field):
    archive = deepcopy(data)
    row = archive["trials"][0]
    hist = archive["inputs"]["P10"]["history"]
    if field == "usage":
        row["usage"]["input_tokens"] = -1
    elif field == "audit":
        hist["audit"][0]["checks"].clear()
    elif field == "dup_marker":
        hist["audit"][1]["duplicate_of"] = "H01"
    elif field == "attempt":
        row["attempts"][0]["score"] = 0
    elif field == "protocol":
        archive["protocol"]["minimum"] = 65
    elif field == "raw":
        row["attempts"][0]["raw"]["wire"] = float("nan")
    elif field == "missing":
        archive["trials"].pop()
    elif field == "duplicate":
        archive["trials"][1] = row
    elif field == "decision":
        row["attempts"][0]["decision"]["goal"]["first"] = ["ZZ99"]
    elif field == "unknown_candidate":
        row["attempts"][0]["decision"] = {"method": "reuse", "candidate_id": "H05"}
    else:
        row[field] = None
    with pytest.raises(ValueError):
        validate(archive)


def test_failure_is_retained_in_denominator(data):
    archive = deepcopy(data)
    row = archive["trials"][0]
    row.update(
        score=0, passed=False, attempts=[], candidates=[], selected=None, error="TimeoutError"
    )
    stats = analyze(archive)["groups"]["all"]["modes"]["agent_cold"]
    assert stats["n"] == 24 and stats["errors"] == 1 and stats["passed"] == 21


def test_model_isolation_and_failure_checkpoints(tmp_path, monkeypatch, data):
    pools = []
    item = data["inputs"]["P10"]
    monkeypatch.setattr(study, "prepare_board", lambda folder, cache, board: (None, 0))
    monkeypatch.setattr(
        study, "Problem", lambda *args: SimpleNamespace(task=TRADE["P10"], evidence=lambda: {})
    )
    monkeypatch.setattr(study, "live_model", lambda *args, **kwargs: "fixture")
    monkeypatch.setattr(study, "build_memory", lambda *args: item["history"]["audit"])

    async def failed(trial, problem, pool, model):
        assert model == "fixture" and not pool.used
        pools.append(pool)
        pool.used.add("seen")
        return [], "TimeoutError", data["trials"][0]["usage"]

    monkeypatch.setattr(study, "execute", failed)
    folder = tmp_path / "P10"
    _, _, rows = asyncio.run(study.run_case(folder, None, "P10", [], data["protocol"], False, None))
    assert len(rows) == len(pools) == 18
    assert all(r["error"] and not r["passed"] and r["score"] == 0 for r in rows)
    assert len(list(folder.rglob("trial.json"))) == 18
    assert sorted(len(p.plans) for p in pools) == [0] * 6 + [1] * 6 + [4] * 6
