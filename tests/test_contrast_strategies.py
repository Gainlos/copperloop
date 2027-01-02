"""Synthetic one-edit invariants. No CAD files or stored evaluation outcomes."""

import itertools
from copy import deepcopy
from fractions import Fraction

import pytest

from copperloop.contrast import strategies
from copperloop.extension import schema
from copperloop.studio import probe


def _circuit(upper="56k", cap="100n", lower=None):
    def part(ref, value, x, *nets):
        return dict(ref=ref, value=value, nets=list(nets), x=x, y=115, angle=90)

    parts = [
        part("C104", cap, 106, "GND", "/MON"),
        part("TP101", "MON", 108, "/MON"),
        part("R105", upper, 110, "/MON", "/LED_PWM"),
    ]
    if lower is not None:
        parts.insert(0, part("R101", lower, 112, "/MON", "GND"))
    return dict(
        parts=parts,
        tracks=[dict(net="/MON", points=[[106, 115], [108, 115]], layer="F.Cu", width=0.25)],
    )


def _values(design):
    d = {p["ref"]: p["value"] for p in design["parts"]}
    return tuple(d[ref] for ref in ("R105", "C104", "R101") if ref in d)


def _plan(scope):
    plan = probe.standard()
    if scope == "nominal":
        plan["conditions"] = [[100, 1, "nominal"]]
    if scope == "minus_short":
        del plan["limits"]["short_ma"]
        del plan["limits"]["short_ctrl_gain"]
    return plan


def _injected(*failures):
    # Synthetic event tests also cover otherwise unreachable gate combinations.
    report = probe.run(_circuit(), _plan("nominal"))
    report.update(status="issues", checks_passed=False, passed=False)
    report["rows"][0]["failed"] = list(failures)
    return report


def test_neighbor_shape_order_and_deep_independence():
    base = _circuit("10k", "100n", "1M")
    original = deepcopy(base)
    options = strategies.variations(base)
    assert [_values(x) for x in options] == [
        ("15k", "100n", "1M"),
        ("10k", "82n", "1M"),
        ("10k", "120n", "1M"),
        ("10k", "100n", "680k"),
    ]
    for proposal in options:
        clone = deepcopy(proposal)
        for p, old in zip(clone["parts"], base["parts"], strict=True):
            p["value"] = old["value"]
        assert clone == base
    options[0]["tracks"][0]["points"][0][0] = 0
    options[0]["parts"][1]["nets"].clear()
    assert options[1]["tracks"] == base["tracks"]
    assert options[1]["parts"][1]["nets"] == original["parts"][1]["nets"]
    for strategy in ("keep", "nearest", "diagnose"):
        result = strategies.choose(base, strategy, None)
        result["design"]["parts"][0]["nets"].clear()
        result["design"]["tracks"].clear()
    assert base == original


@pytest.mark.parametrize("divider", [False, True])
def test_complete_public_grid_neighbors_and_relative_distance(divider):
    catalogs = [schema.RESISTORS, schema.CAPACITORS]
    if divider:
        catalogs.append(schema.RESISTORS)

    def magnitude(label):
        return int(label[:-1]) * (1000 if label[-1] in "Mu" else 1)

    count = 0
    for values in itertools.product(*catalogs):
        base = _circuit(*values)
        expected = []
        for j, catalog in enumerate(catalogs):
            x = magnitude(values[j])
            for index, w in enumerate(catalog):
                if abs(index - catalog.index(values[j])) != 1:
                    continue
                y = magnitude(w)
                current = (*values[:j], w, *values[j + 1 :])
                expected.append((max(Fraction(x, y), Fraction(y, x)), j, y, current))
        assert [_values(o) for o in strategies.variations(base)] == [e[-1] for e in expected]
        assert _values(strategies.choose(base, "nearest")["design"]) == min(expected)[-1]
        count += 1
    assert count == (4046 if divider else 238)


def test_forced_nearest_tie_and_keep_ignore_report_and_solver(monkeypatch):
    base = _circuit("33k", "10n", "33k")

    def no_probe(*args):
        pytest.fail("unexpected extra self-test")

    class Unreadable(dict):
        def get(self, *args):
            pytest.fail("unexpected report access")

    monkeypatch.setattr(probe, "run", no_probe)
    report = Unreadable()
    assert strategies.choose(base, "keep", report) == {"design": base, "reason": "keep"}
    assert _values(strategies.choose(base, "nearest", report)["design"]) == ("39k", "10n", "33k")


def test_role_permutation_and_identifier_changes_are_irrelevant(monkeypatch):
    report = _injected("mon_gain")
    initial = deepcopy(report)
    monkeypatch.setattr(probe, "run", lambda *_: pytest.fail("unexpected solve"))
    base = _circuit("33k", "10n", "33k")
    for order in itertools.permutations(range(4)):
        modified = deepcopy(base)
        modified["parts"] = [modified["parts"][n] for n in order]
        for n, part in enumerate(modified["parts"]):
            part["nets"].reverse()
            part["ref"] = {"R101": "R104", "R105": "R102", "C104": "C101"}.get(
                part["ref"], part["ref"]
            )
            part["x"] = 125 + n
            part["angle"] = 270
        nearest = strategies.choose(modified, "nearest", report)["design"]
        diagnose = strategies.choose(modified, "diagnose", report)["design"]
        for proposal, ref in ((nearest, "R102"), (diagnose, "R104")):
            expected = deepcopy(modified)
            next(p for p in expected["parts"] if p["ref"] == ref)["value"] = "39k"
            assert proposal == expected
    assert report == initial


@pytest.mark.parametrize("scope", ["nominal", "full", "minus_short"])
def test_no_failure_retains_draft_for_three_real_self_tests(scope):
    base = _circuit()
    report = probe.run(base, _plan(scope))
    assert report["status"] == ("clean" if scope == "full" else "incomplete")
    assert strategies.choose(base, "diagnose", report) == dict(design=base, reason="no_failure")
    assert strategies.choose(base, "nearest", report)["design"] != base


@pytest.mark.parametrize("scope", ["nominal", "full", "minus_short"])
def test_omitting_fault_excludes_exactly_that_signal(scope):
    base = _circuit("10k", "470n")
    report = probe.run(base, _plan(scope))
    result = strategies.choose(base, "diagnose", report)
    if scope == "minus_short":
        assert result == dict(design=base, reason="no_failure")
    else:
        assert result["reason"] == "diagnose_short_ma"
        assert result["design"] == _circuit("15k", "470n")


def test_nominal_only_cannot_observe_other_cases():
    base = _circuit("47k", "150n")
    one = probe.run(base, _plan("nominal"))
    full = probe.run(base, _plan("full"))
    assert strategies.choose(base, "diagnose", one)["design"] == base
    result = strategies.choose(base, "diagnose", full)
    assert result["design"] == _circuit("47k", "120n")
    full["rows"].reverse()
    for row in full["rows"]:
        row["values"] = {"irrelevant": 42}
    assert strategies.choose(base, "diagnose", full) == result


@pytest.mark.parametrize(
    ("gates", "lower", "want"),
    [
        (("short_ma",), None, ("68k", "100n")),
        (("ctrl_gain", "mon_gain"), None, ("68k", "100n")),
        (("short_ctrl_gain", "ctrl_gain"), "220k", ("68k", "100n", "220k")),
        (("mon_gain",), None, ("47k", "100n")),
        (("mon_gain", "mon_t95_ms"), "680k", ("56k", "100n", "1M")),
        (("mon_t95_ms", "mon_ripple_mv_pp"), None, ("56k", "82n")),
        (("mon_ripple_mv_pp",), "220k", ("56k", "120n", "220k")),
    ],
)
def test_single_priority_action_regardless_of_failure_order(gates, lower, want):
    base = _circuit(lower=lower)
    report = _injected(*reversed(gates))
    result = strategies.choose(base, "diagnose", report)
    assert result["reason"] == "diagnose_" + gates[0]
    assert _values(result["design"]) == want
    assert result["design"] in strategies.variations(base)


def test_no_second_choice_at_catalog_boundary_or_unsupported_gate():
    base = _circuit("1M", "330n")
    result = strategies.choose(base, "diagnose", _injected("short_ma", "mon_t95_ms"))
    assert result == dict(design=base, reason="boundary_short_ma")
    assert strategies.choose(base, "diagnose", _injected("mon_step_v")) == dict(
        design=base, reason="unhandled_failure"
    )


def test_missing_invalid_or_uncertain_observations_prevent_an_edit():
    base = _circuit()
    active = _injected("mon_t95_ms")
    disputed = deepcopy(active)
    disputed["rows"][0]["unresolved"] = ["ctrl_gain"]
    wrong_plan = deepcopy(active)
    wrong_plan["limits"]["mon_t95_ms"] = 100
    wrong_condition = deepcopy(active)
    wrong_condition["rows"][0]["condition"] = [0, 1, "low"]
    excluded = probe.run(_circuit("10k", "470n"), _plan("minus_short"))
    excluded["rows"][0]["failed"] = ["short_ma"]
    for report in (
        None,
        {},
        active | {"status": "invalid"},
        active | {"status": "unsupported"},
        active | {"errors": ["network_unresolved"]},
        active | {"rows": []},
        disputed,
        wrong_plan,
        wrong_condition,
        excluded,
    ):
        assert strategies.choose(base, "diagnose", report)["design"] == base


def test_unrecognized_inputs_and_out_of_scope_networks_rejected():
    with pytest.raises(ValueError, match="unknown_strategy"):
        strategies.choose(_circuit(), "search")
    wrong = _circuit()
    wrong["parts"][0]["nets"] = ["/MON", "/LED_PWM"]
    duplicate = _circuit()
    duplicate["parts"].append(duplicate["parts"][0] | {"ref": "C105", "x": 122})
    for proposal in (None, wrong, duplicate):
        with pytest.raises(ValueError):
            strategies.variations(proposal)
        with pytest.raises(ValueError):
            strategies.choose(proposal, "keep")
