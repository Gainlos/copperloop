"""Only synthetic channel proposals, observations and preflight reports."""

from copy import deepcopy

import pytest

from copperloop.revisionlab import participant

SNAPSHOT = "3c" * 32


def _cell(x, y, resistance=330):
    return dict(
        origin=[x + 2, y, 0],
        sign=1,
        tap=[x, y],
        via=False,
        stub=None,
        bends=[],
        series_k=resistance,
        shunt_k=680,
    )


class _Work:
    def __init__(self, mode="revise", fault="short", affected=None, dual=False):
        channels = [_cell(25, 25)]
        if dual:
            channels.append(_cell(25, 35))
        self.draft = dict(mode=mode, channels=channels, snapshot=SNAPSHOT)
        checks = {k: "fail" if k == fault else "pass" for k in ("short", "open", "clearance")}
        if affected is None:
            affected = [0] if fault else []
        self.report = dict(
            snapshot=SNAPSHOT, status="complete", checks=checks, affected=affected, other=False
        )
        self.calls = []

    def ask(self, name, args):
        self.calls.append((name, args))
        if name == "draft":
            assert len(self.calls) == 1 and not args
            return self.draft
        if name == "preflight":
            assert len(self.calls) == 2 and args == {"snapshot": SNAPSHOT}
            return self.report
        raise AssertionError("unexpected geometry request")


def _planned(monkeypatch, fresh):
    uses = []

    def plan(ask):
        uses.append(True)
        assert len(uses) == 1
        return dict(
            channels=fresh, status="proposed" if fresh else "no_layout", pairs=289, steps=77
        )

    monkeypatch.setattr(participant.search, "solve", plan)
    return uses


@pytest.mark.parametrize("mode", ["report", "restart", "revise"])
def test_binding_and_coverage_fail_closed_for_every_arm(mode):
    for mutation, code in [
        ({"snapshot": "2" * 64}, "snapshot_mismatch"),
        ({"status": "partial"}, "partial"),
        ({"status": "timeout"}, "timeout"),
        ({"status": "pass"}, "invalid_preflight"),
        ({"other": 1}, "invalid_preflight"),
        ({"checks": {"short": "fail"}}, "invalid_preflight"),
        (
            {"checks": {"open": "pass", "short": "fail", "clearance": "unknown"}},
            "invalid_preflight",
        ),
        ({"affected": [True]}, "invalid_affected"),
        ({"affected": [1]}, "invalid_affected"),
        ({"affected": [0, 0]}, "invalid_affected"),
        ({"solution": "forbidden"}, "invalid_preflight"),
    ]:
        host = _Work(mode)
        host.report.update(mutation)
        result = participant.solve(host.ask)
        assert result == dict(
            status="declined", reason=code, channels=None, queries=2, pairs=0, steps=0
        )
        assert [name for name, _ in host.calls] == ["draft", "preflight"]


def test_invalid_draft_stops_before_any_unbound_preflight():
    for change in [
        {"mode": "other"},
        {"snapshot": "B" * 64},
        {"snapshot": None},
        {"channels": []},
        {"channels": [_cell(18, 4) | {"sign": False}]},
        {"channels": [_cell(4, 6) | {"tap": [0, 0]}]},
        {"channels": [_cell(8, 9) | {"origin": [1, 2, 35]}]},
        {"extra": None},
    ]:
        host = _Work()
        host.draft.update(change)
        reply = participant.solve(host.ask)
        assert reply["status"] == "declined" and reply["reason"] == "invalid_draft"
        assert host.calls == [("draft", {})]


@pytest.mark.parametrize("fault", [None, "open", "short", "clearance"])
def test_report_preserves_the_draft_even_after_an_observed_failure(fault):
    host = _Work("report", fault=fault)
    result = participant.solve(host.ask)
    assert result == dict(
        status="retained",
        reason="report_only",
        channels=host.draft["channels"],
        queries=2,
        pairs=0,
        steps=0,
    )
    result["channels"][0]["origin"][0] += 1
    assert result["channels"] != host.draft["channels"]


def test_revision_keeps_a_clean_draft_and_declines_unlocalized_or_other_faults():
    cases = [
        (_Work(fault=None), "retained", "no_observed_fault"),
        (_Work(fault="short", affected=[]), "declined", "unlocalized"),
        (_Work(fault=None, affected=[0]), "declined", "inconsistent_preflight"),
    ]
    other = _Work()
    other.report["other"] = True
    cases.append((other, "declined", "other_diagnostics"))
    for host, status, reason in cases:
        response = participant.solve(host.ask)
        assert response["status"] == status and response["reason"] == reason
        assert response["queries"] == 2 and response["steps"] == response["pairs"] == 0


@pytest.mark.parametrize("fault,other", [(None, False), ("short", False), (None, True)])
def test_restart_replans_every_channel_regardless_of_valid_preflight_outcome(
    monkeypatch, fault, other
):
    host = _Work("restart", fault, dual=True)
    host.report["other"] = other
    fresh = [_cell(35, 25, 470), _cell(35, 35, 470)]
    uses = _planned(monkeypatch, fresh)
    result = participant.solve(host.ask)
    assert uses == [True] and result["status"] == "revised" and result["channels"] == fresh
    assert result["reason"] == "replanned" and result["pairs"] == 289 and result["steps"] == 77


@pytest.mark.parametrize("affected", [[0], [1], [1, 0]])
def test_revise_merges_only_affected_geometry_and_preserves_all_resistances(monkeypatch, affected):
    host = _Work(affected=affected, dual=True)
    before = deepcopy(host.draft)
    fresh = [_cell(35, 25, 470), _cell(35, 35, 470)]
    fresh[0].update(via=True, stub=[34, 25], sign=-1, bends=[[36, 26]])
    uses = _planned(monkeypatch, fresh)
    result = participant.solve(host.ask)
    assert uses == [True] and host.draft == before
    assert result["status"] == "revised" and result["reason"] == "affected_geometry"
    for i, channel in enumerate(result["channels"]):
        expected = fresh[i] | {"series_k": 330} if i in affected else before["channels"][i]
        assert channel == expected


def test_geometry_merge_with_retained_sibling_detects_a_collision(monkeypatch):
    host = _Work(dual=True, affected=[0])
    _planned(monkeypatch, [_cell(25, 35), _cell(30, 25)])
    result = participant.solve(host.ask)
    assert result["status"] == "declined" and result["reason"] == "merged_conflict"
    assert result["channels"] is None


def test_unchanged_is_retained_and_no_layout_is_an_explicit_refusal(monkeypatch):
    host = _Work()
    _planned(monkeypatch, [_cell(25, 25, 470)])
    result = participant.solve(host.ask)
    assert result["status"] == "retained" and result["reason"] == "unchanged_geometry"
    _planned(monkeypatch, None)
    result = participant.solve(_Work("restart").ask)
    assert result["status"] == "declined" and result["reason"] == "no_layout"
    assert result["channels"] is None


def test_planner_cannot_repeat_a_preflight(monkeypatch):
    def plan(ask):
        assert ask("preflight", {}) is None
        return dict(channels=None, status="bad_response", pairs=0, steps=0)

    monkeypatch.setattr(participant.search, "solve", plan)
    host = _Work()
    result = participant.solve(host.ask)
    assert result["reason"] == "unexpected_query" and result["queries"] == len(host.calls) == 2


def _brief():
    return dict(
        profile="v45",
        fixture="pull",
        ports=1,
        max_radius=14,
        max_calls=32,
        grid=[
            100,
            120,
            150,
            180,
            220,
            270,
            330,
            390,
            470,
            560,
            680,
            820,
            1000,
            1200,
            1500,
            1800,
            2200,
        ],
        requirements=dict(
            old_k=10,
            drivers_k=[0.020, 0.080],
            loads_k=[1000, 4700],
            port_pf=[10, 40],
            high=[0.5, 0.72],
            swing=0.45,
            normal=0.025,
            short=0.05,
            deadline_ns=25000,
        ),
    )


def test_real_planner_obeys_the_aggregate_32_call_limit():
    host = _Work()
    requests = []

    def ask(name, args):
        requests.append(name)
        if name in ("draft", "preflight"):
            return host.ask(name, args)
        if name == "brief":
            return _brief()
        assert name == "anchors"
        return dict(total=1000, offset=args["offset"], rows=[{}], next_offset=args["offset"] + 1)

    result = participant.solve(ask)
    assert result == dict(
        status="declined", reason="query_budget", channels=None, queries=32, pairs=289, steps=0
    )
    assert requests == ["draft", "preflight", "brief"] + ["anchors"] * 29


@pytest.mark.parametrize("mode,fault", [("restart", None), ("revise", "clearance")])
def test_real_search_receives_only_synthetic_contacts_and_geometry(mode, fault):
    host = _Work(mode, fault)
    requests = []

    def ask(name, args):
        requests.append(name)
        if name in ("draft", "preflight"):
            return host.ask(name, args)
        if name == "brief":
            return _brief()
        if name == "anchors":
            return dict(
                total=1,
                rows=[dict(kind="through", at=[25, 25], layer="*")],
                offset=0,
                next_offset=None,
            )
        assert name == "window"
        rows = [
            dict(kind=kind, layer=layer, port=None, shape="rect", bounds=[17, 17, 33, 33])
            for kind, layer in (("outline", "*"), ("ground", "B.Cu"))
        ]
        return dict(total=2, rows=rows, offset=0, next_offset=None, coverage="features")

    result = participant.solve(ask)
    assert result["status"] == "revised"
    assert result["queries"] == 5 and result["pairs"] == 289 and 0 < result["steps"] <= 131072
    assert requests == ["draft", "preflight", "brief", "anchors", "window"]
    assert result["channels"][0]["origin"] != host.draft["channels"][0]["origin"]
    if mode == "revise":
        assert result["channels"][0]["series_k"] == 330
