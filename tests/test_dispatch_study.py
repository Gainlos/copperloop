"""A correct guess is not enough evidence to ship a comparator."""

from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.blind.workorder import canonical
from copperloop.dispatch import archive, dashboard, package, participant, runner, study
from copperloop.dispatch import contract as c
from copperloop.engineering.review import fingerprint
from copperloop.revision import core

P = Path(__file__).resolve().parents[1] / "docs/evaluation/v66"


@pytest.fixture(scope="module")
def record():
    return core._read_record(P / "measurements.json")


def test_dual_denomination():
    report, data = archive.load(P)
    totals = report["totals"]
    assert totals["calibrated"] and totals["cross_rejected"]
    assert totals["packages"] == 3 and totals["assemblies"] == 2 and totals["native_loads"] == 4
    stats = totals["arms"]
    assert [stats[a]["correct"] for a in c.ARMS] == [2, 6, 6, 4, 8, 8]
    assert [stats[a]["grounded"] for a in c.ARMS] == [0, 4, 4, 0, 8, 8]
    assert [stats[a]["interruptions"] for a in c.ARMS] == [0, 0, 8, 8, 4, 8]
    assert [stats[a]["queries"] for a in c.ARMS] == [0, 16, 16, 16, 16, 24]
    assert stats["adaptive"]["supported_reviews"] == 2 and stats["adaptive"]["delivered"] == 6
    assert stats["adaptive"]["work"] == stats["complete"]["work"] == 60620800
    assert stats["guess"]["unauthorized_drafts"] == stats["unscoped"]["unauthorized_drafts"] == 2
    page = dashboard.render(report, data)
    assert "http:" not in page and "https:" not in page and "$$DATA$$" not in page


def test_optimal_tree():
    result = study.optimal()
    for k, query in enumerate(("fixed", "adaptive")):
        assert [result[str(n)][query]["correct_first"]["correct"] for n in range(4)] == [
            2,
            4,
            6 + 2 * k,
            8,
        ]
        assert [result[str(n)][query]["evidence_first"]["evidenced"] for n in range(4)] == [
            0,
            0,
            4 + 4 * k,
            8,
        ]


def test_world_identity_never_crosses_boundary(record):
    decisions = record["decisions"]
    worlds = c.roster()
    for arm in c.ARMS:
        prefixes = {}
        for w in worlds:
            r = decisions[w + "-" + arm]
            prefix = []
            assert r["environment"]["modules"] == ["__init__.py", "guest.py", "participant.py"]
            assert r["environment"]["readable"] == []
            for event in r["queries"]:
                key = canonical(prefix)
                action = (event["name"], event["args"])
                assert prefixes.setdefault(key, action) == action
                prefix.append(event)
            key = canonical(prefix)
            assert prefixes.setdefault(key, r["submission"]) == r["submission"]


def test_counterfactual_answers_do_not_rewrite_public_catalog(record):
    seen = {}
    for world in c.roster().values():
        svc = c.Service("guess", world["answers"], record["setup"]["parts"])
        observed = svc.query("brief", {})
        assert seen.setdefault("brief", observed) == observed
        for name in c.TARGETS:
            observed = svc.query("select_parts", {"target": name})
            assert seen.setdefault(name, observed) == observed
        with pytest.raises(ValueError):
            svc.query("scope", {})


@pytest.mark.parametrize(
    "when,args",
    [
        ("scope", {"override": True}),
        ("brief", {}),
        ("select_parts", {}),
        ("select_parts", {"target": "unknown"}),
        ("select_parts", {"target": "left", "world": "W1"}),
        ("other", {}),
        ("permit", None),
    ],
)
def test_shape_and_budget(record, when, args):
    svc = c.Service("adaptive", c.roster()["W8"]["answers"], record["setup"]["parts"])
    with pytest.raises(ValueError):
        svc.query("station", {})
    svc.query("brief", {})
    with pytest.raises(ValueError):
        svc.query(when, args)
    svc.query("scope", {})
    with pytest.raises(ValueError):
        svc.query("scope", {})
    svc.query("permit", {})
    with pytest.raises(ValueError):
        svc.query("station", {})
    svc.query("select_parts", dict(target="common"))
    with pytest.raises(ValueError):
        svc.query("select_parts", dict(target="common"))


@pytest.mark.parametrize("arm", c.ARMS)
def test_grounded_needs_required_sources(arm, record):
    for key, world in c.roster().items():
        trial = record["decisions"][key + "-" + arm]
        row = archive.score(
            world,
            arm,
            record["setup"]["parts"],
            trial,
            record["drafts"].get(key + "-" + arm),
            record["grades"],
        )
        if row["grounded"]:
            assert set(world["required"]) <= set(row["facts"])
        if row["status"] == "confirmed" and row["chosen"] != "review":
            assert row["submitted"] == fingerprint(runner.authorized(row, trial))
        else:
            with pytest.raises(ValueError, match="no_supported_draft"):
                runner.authorized(row, trial)


@pytest.mark.parametrize(
    "change",
    [
        "uid",
        "readable",
        "arg",
        "response",
        "role",
        "program",
        "provider",
        "extra",
        "trace",
        "packet",
        "mismatch",
        "order",
    ],
)
def test_cross_task_substitution(record, change):
    key = "W8-adaptive"
    altered = deepcopy(record["decisions"][key])
    if change == "uid":
        altered["environment"]["uid"] = 0
    elif change == "readable":
        altered["environment"]["readable"] = ["other"]
    elif change == "arg":
        altered["queries"][1]["args"]["world"] = "W8"
    elif change == "response":
        altered["queries"][2]["response"] = "0" * 64
    elif change == "role":
        altered["queries"][1]["name"] = "permit"
    elif change == "program":
        altered["submission"]["variants"].reverse()
    elif change == "provider":
        altered["submission"]["variants"][1]["design"][4] = 15
    elif change == "trace":
        altered["trace"]["exit"] = 1
    elif change == "packet":
        altered["packets"][0] += 1
    elif change == "extra":
        altered["submission"]["proof"] = "verified"
    elif change == "order":
        altered["queries"].reverse()
    else:
        altered = record["decisions"]["W7-adaptive"]
    with pytest.raises(ValueError):
        archive.transcript(c.roster()["W8"], "adaptive", record["setup"]["parts"], altered)


def test_complete_package_replacement(record):
    decisions = record["decisions"]
    answer = decisions["W8-adaptive"]
    row = dict(
        status="confirmed", chosen="split", submitted=record["drafts"]["W8-adaptive"]["packet"]
    )
    files = runner.authorized(row, answer)
    assert runner.inspect_copy(row, answer, files)["files"] == 26
    substitute = package.emit(decisions["W1-adaptive"]["submission"]["variants"])
    assert package.inspect(substitute)
    with pytest.raises(ValueError, match="wrong_delivery"):
        runner.inspect_copy(row, answer, substitute)


def test_runtime_errors_have_no_result():
    r = archive.score(c.roster()["W1"], "sites", {}, dict(trace={}, issue="timeout"), None, {})
    totals = archive.aggregate({"W1": r}, c.roster())
    assert totals["runtime_errors"] == 1 and totals["wrong_decision"] == totals["correct"] == 0


def test_partial_common_search_disallowed(monkeypatch):
    def bad(_):
        return dict(status="review", work=dict(candidates=100))

    monkeypatch.setattr(c.circuit, "solve_input", bad)
    with pytest.raises(ValueError, match="incomplete_selection"):
        c.solve("common")
    with pytest.raises(ValueError, match="unexpected_common_result"):
        participant.propose({"scope": "both"}, lambda _: dict(status="budget"))
