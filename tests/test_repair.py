"""Recovery must not use withheld solutions or bypass the original physical gates."""

import json
import shutil
from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.cli import main
from copperloop.placement import repair
from copperloop.placement.calibration import load_public
from copperloop.placement.controller import submit_goal
from copperloop.placement.dataset import LIMIT, Plan, TradeGoal
from copperloop.placement.generate import NAMES
from copperloop.placement.search import BEAM, solve_goal
from copperloop.real.sources import DEFAULT_CACHE, PLACEMENT_SOURCES

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs/calibration"
MODELS = json.loads((DOCS / "models.json").read_bytes())
CASES = ["RP2040-02C", "RP2040-03C", "ORBIT-04S"]


def view(key):
    return json.loads((DOCS / "tasks" / f"{key}.json").read_bytes())["observation"]


def history_row(key, index=0):
    # Synthetic telemetry around the old public decisions for pure solver tests.
    a = deepcopy(MODELS[key]["attempts"][index])
    v = view(key)
    blocked = key.startswith("RP")
    a.update(
        legal=True,
        span_total=10,
        spans=[dict(span=2) for lnk in v["links"]],
        trade=dict(
            feasible=not blocked,
            raw=dict(wire=None if blocked else 11, crowded=7 if not blocked else None),
            points={k: 0 for k in v["trade"]["weights"]},
        ),
        probe=dict(
            nets={
                lnk["net"]: dict(valid=True, connected=True, within_limit=True, length_mm=2)
                for lnk in v["links"]
            }
        ),
    )
    if blocked:
        a["probe"]["nets"][v["links"][-1]["net"]].update(connected=False, within_limit=False)
    return a


def test_classify_failing_links_and_bound_budget():
    key = "RP2040-02C"
    v = view(key)
    row = history_row(key)
    diag = repair.diagnose(v, [row])
    assert diag["focus"] == ["R2"] and diag["issues"] == [dict(net="/USB_D-", kind="blocked")]
    row["probe"]["nets"]["/USB_D-"].update(connected=True, length_mm=20)
    row["spans"][0]["span"] = 10
    assert {f["kind"] for f in repair.failures(v, row)} == {"span", "length"}
    assert repair.diagnose(v, [row, row])["widths"][1] > diag["widths"][1]
    row.update(legal=False, probe=None, issues=dict(overlaps=[["R6", "U2"]], edge=[], outside=[]))
    assert repair.failures(v, row)[0]["kind"] == "geometry"
    for history in ([], [row] * LIMIT, [row | dict(passed=True)]):
        with pytest.raises(ValueError):
            repair.diagnose(v, history)


def test_anchor_backtracks_and_remembers_route_risk(monkeypatch):
    key = "ORBIT-04S"
    v = view(key)
    best = history_row(key)
    worse = history_row(key, 1)
    worse["trade"]["feasible"] = False
    worse["probe"]["nets"][v["links"][0]["net"]]["connected"] = False
    history = [best, worse]
    snapshot = deepcopy(history)
    calls = []
    search = repair.batch_plans

    def observe(view, mode, goal, previous, **kwargs):
        calls.append((goal.scope, previous[-1].model_dump(mode="json"), kwargs["beam"]))
        return search(view, mode, goal, previous, **kwargs)

    monkeypatch.setattr(repair, "batch_plans", observe)
    proposal, trace = repair.recover(v, TradeGoal.model_validate(worse["goal"]), history)
    assert trace["backtrack"] and trace["anchor"] == 1 and trace["route_risk"]
    assert [c[0] for c in calls] == ["refine", "global"]
    assert calls[0][1] == best["plan"]
    assert sum(c[2] for c in calls) == BEAM
    assert history == snapshot and proposal.model_dump(mode="json") not in [
        a["plan"] for a in history
    ]


def test_no_duplicate_or_failed_branch_is_silently_measured(monkeypatch):
    v = view("ORBIT-04S")
    row = history_row("ORBIT-04S")
    request = TradeGoal.model_validate(row["goal"])
    monkeypatch.setattr(repair, "batch_plans", lambda *args, **kw: [])
    with pytest.raises(ValueError, match="No distinct"):
        repair.recover(v, request, [row])
    with pytest.raises(ValueError, match="Prioritize"):
        repair.recover(v, request.model_copy(update={"first": ["UNKNOWN"]}), [row])
    assert main(["place", "solve", "missing", "--plan", "not-read", "--recover"]) != 0


def test_exit_cost_uses_only_visible_geometry():
    v = view("RP2040-02C")
    axes = repair.escape_axes(v)
    assert axes["U2.46"] == pytest.approx((-1, 0))
    pins = v["fixed_pins"] | {"R2.2": (115, 106)}
    assert repair.access_cost(v, axes, pins) < repair.access_cost(
        v, axes, pins | {"R2.2": (118, 102)}
    )
    assert repair.escape_axes(v | dict(obstacles=[])) == {}


@pytest.mark.parametrize("key", CASES)
def test_original_goal_sequence_and_recovery_are_independently_reproducible(tmp_path, key):
    doc = json.loads((DOCS / "tasks" / f"{key}.json").read_bytes())
    b = doc["board"]
    if (
        not shutil.which("kicad-cli")
        or not (DEFAULT_CACHE / b / PLACEMENT_SOURCES[b]["commit"]).exists()
    ):
        pytest.skip("Requires pinned project and KiCad CLI")
    problem = load_public(tmp_path, DEFAULT_CACHE, doc)
    records = []
    for i, a in enumerate(MODELS[key]["attempts"]):
        goal = TradeGoal.model_validate(a["goal"])
        if not i:
            assert solve_goal(problem.view, goal, []) == Plan.model_validate(a["plan"])
        submit = repair.submit_repair if i else submit_goal
        actual = submit(problem, tmp_path / f"s{i}", goal, records)
        if i == 0:
            assert actual["score"] == a["score"]
        else:
            trace = actual["repair"]
            assert sum(b["beam"] for b in trace["branches"]) == BEAM
            assert actual["plan"] not in [r["plan"] for r in records]
        records.append(actual)
        if actual["passed"]:
            break
    assert records[-1]["passed"] and all(records[-1]["checks"].values())


def test_extra_tasks_are_exactly_the_new_eligible_pairs():
    archive = json.loads((ROOT / "docs/recovery/extension.json").read_bytes())
    earlier = json.loads((DOCS / "summary.json").read_bytes())
    old = {c["id"]: c for c in earlier["cases"]}
    new = [c for c in archive["cases"] if c["id"] not in old]
    assert all(old[c["id"]] == c for c in archive["cases"] if c["id"] in old)
    assert len(new) == 6 and all(c["board"] in NAMES for c in new)
    public = {p.stem for p in (ROOT / "docs/recovery/tasks").glob("*.json")}
    assert {c["id"] for c in new if c["status"] == "accepted"} == public


def test_restart_can_win_when_guided_branch_is_empty(monkeypatch):
    key = "RP2040-02C"
    v, row = view(key), history_row(key)
    alternate = Plan.model_validate(MODELS[key]["attempts"][1]["plan"])
    responses = iter([[], [alternate]])
    monkeypatch.setattr(repair, "batch_plans", lambda *args, **kwargs: next(responses))
    proposal, trace = repair.recover(v, TradeGoal.model_validate(row["goal"]), [row])
    assert proposal == alternate and trace["chosen"] == "restart"
    assert trace["branches"][0]["options"] == []


@pytest.fixture
def archive(monkeypatch):
    path = ROOT / "docs/recovery"
    monkeypatch.syspath_prepend(str(path))
    import evidence
    import experiment

    plan = experiment.protocol()
    assert plan == json.loads((path / "protocol.json").read_bytes())
    return evidence, plan, json.loads((path / "summary.json").read_bytes())


def test_paired_results_and_standalone_report(archive, tmp_path):
    evidence, plan, data = archive
    evidence.render(tmp_path, data, plan)
    stats = json.loads((tmp_path / "statistics.json").read_bytes())
    assert stats == json.loads((ROOT / "docs/recovery/statistics.json").read_bytes())
    hard = stats["hard"]
    assert (hard["baseline"]["n"], hard["gains"], hard["losses"]) == (12, 4, 0)
    assert hard["matched"] == dict(n=2, baseline=1, recovery=2)
    assert stats["regression"]["recovery"]["n"] == 14
    assert stats["additional"]["recovery"]["n"] == 5
    assert sum(len(rows) for rows in data["trials"].values()) == 56
    html = (tmp_path / "index.html").read_text()
    embedded = json.loads(html.split('id="data" type="application/json">')[1].split("</script>")[0])
    assert embedded["trials"] == data["trials"]
    assert embedded["statistics"] == stats


@pytest.mark.parametrize(
    "bad", ["position", "score", "widths", "anchor", "merit", "route_risk", "missing"]
)
def test_archive_rejects_corrupt_pairs_and_recovery_evidence(archive, bad):
    evidence, plan, data = archive
    rows = data["trials"]["RP2040-03C"]
    row = next(r for r in rows if r["repeat"] == 4 and r["mode"] == "recovery")
    last = row["attempts"][-1]
    trace = last["repair"]
    assert trace["backtrack"] and trace["route_risk"]
    if bad == "position":
        row["position"] = 3 - row["position"]
    elif bad == "score":
        last["score"] += 1
    elif bad == "widths":
        trace["widths"][0] += 1
    elif bad == "anchor":
        trace.update(anchor=2, backtrack=False)
    elif bad == "merit":
        trace["branches"][0]["options"][0]["merit"] += 1
    elif bad == "route_risk":
        trace["route_risk"] = False
    else:
        rows.pop()
    with pytest.raises(ValueError):
        evidence.validate(data, plan)
