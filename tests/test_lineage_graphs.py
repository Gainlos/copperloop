"""No real design or file cache is needed for the development audit tests."""

import json
import random
from copy import deepcopy
from pathlib import Path
from types import SimpleNamespace

import pytest

from copperloop.blind.workorder import canonical
from copperloop.lineage import development as d
from copperloop.lineage import graphs as g

IMAGE = "sha256:" + "b" * 64


def _example(refs=("P1", "R1", "R2"), fp="lib:def"):
    a, b, c = refs
    return g.anonymous(
        (
            {a: (fp, "USB-C"), b: (fp, "5.1k"), c: (fp, "5.1k")},
            {a: "USB", b: "R", c: "R"},
            [((a, "A5"), (b, "1")), ((a, "B5"), (c, "1")), ((a, "A1"), (b, "2"), (c, "2"))],
            {a: {"A1", "A5", "B5"}, b: {"1", "2"}, c: {"1", "2"}},
        )
    )


def test_references_files_order_and_resistor_polarity_do_not_identify_sources():
    a = _example()
    b = _example(("Connector_998", "AAA", "ZZZ"), "unrelated:package")
    b = d.permuted(b, random.Random(1221))
    b = g.Graph(
        b.labels,
        tuple(tuple((i, {"1": "2", "2": "1"}.get(p, p)) for i, p in net) for net in b.groups),
    )
    assert g.refinement(a) == g.refinement(b)
    r = g.compare(a, b)
    assert r["same_refinement"] and r["usb_pattern"] and r["decision"] == "review"
    assert not r["initial_possible"]
    assert r == g.compare(b, a)
    assert "5.1k" not in str(r) and "AAA" not in str(r)


def test_directional_pins_are_distinct_and_rails_do_not_dominate_matching():
    a = _example()
    b = g.Graph(
        a.labels, tuple(tuple((i, "A6" if p == "A5" else p) for i, p in net) for net in a.groups)
    )
    assert g.refinement(a) != g.refinement(b)
    assert not g.compare(a, b)["usb_pattern"]
    bus = g.Graph((("chip", "test1"),) * 8, (tuple((n, "p") for n in range(8)),))
    assert not any(g.adjacency(bus))
    assert g.compare(bus, bus)["decision"] == "review"


def test_repeated_neighbours_do_not_multiply_pair_support():
    a = g.Graph((("chip", "d1"),) + (("resistor", "13k"),) * 2, (((0, "5"), (1, "1"), (2, "1")),))
    b = g.Graph(a.labels[:2], (((0, "5"), (1, "2")),))
    r = g.compare(a, b)
    assert r["best"]["shared_peers"] == 1
    assert not r["initial_possible"] and r["decision"] == "insufficient_signal"


@pytest.mark.parametrize("family", list(d.FAMILIES))
def test_synthetic_controls_and_first_screen_stress_warnings(family):
    pairs = []
    for i in range(4):
        a, b = (d.synthetic(family, i, side) for side in (0, 1))
        r = g.compare(a, b)
        assert r == g.compare(b, a)
        assert r == g.compare(d.permuted(a, random.Random(i)), d.permuted(b, random.Random(i + 1)))
        replay = g.classify(r["same_refinement"], r["usb_pattern"], r["local"])
        assert replay == {k: v for k, v in r.items() if k != "local"}
        pairs.append(r)
    if family == "usb_pair":
        assert all(r["usb_pattern"] and r["decision"] == "review" for r in pairs)
    if family in ("reference_block", "common_filter"):
        assert sum(r["initial_possible"] for r in pairs) == 3
    expected = 3 if family == "common_filter" else 0
    assert sum(r["decision"] == "possible_lineage" for r in pairs) == expected


@pytest.mark.parametrize(
    "groups",
    [(((0, "1"), (0, "1")),), (((0, "1"), (1, "2")),), (((0, "1"), (False, "2")),), (((0, "1"),),)],
)
def test_invalid_terminal_graphs_raise(groups):
    bad = g.Graph((("chip", "x"),), groups)
    with pytest.raises(ValueError):
        g.compare(bad, bad)


def _fixture():
    # Fabricated counts to exercise static validation, never empirical evidence.
    rows = []
    for group, case, sizes, synthetic in d._plan():
        if synthetic is None:
            synthetic = dict(
                local=[], **g.classify(case.endswith("rename_reorder"), case == "CTL01_PWR10", [])
            )
        rows.append(dict(group=group, case=case, parts=sizes, **synthetic))
    summary = {
        k: dict(dev=True, validated=True, parts=n, nets=m) for k, (n, m, _) in d.DIMENSIONS.items()
    }
    return dict(cases=rows, verified=summary, invariance_checks=84)


def test_replay_and_review_queue_require_no_native_data(monkeypatch):
    monkeypatch.setattr(d, "_bundle", lambda *_: pytest.fail("audit tried to read source data"))
    report = d._receipt(IMAGE, _fixture())
    copy = deepcopy(report)
    result = d.audit(json.loads(canonical(report)))
    assert report == copy
    assert result["pairs"] == 42 and result["invariance_checks"] == 84
    assert not result["automatic_merge"] and result["post_hoc_two_hop"]
    assert result["scope"] == "dev"
    queue = result["review_queue"]
    assert len(queue) == 6 and queue[0]["case"] == "CTL01_PWR10"
    assert all(item["status"] == "pending_manual_review" for item in queue)
    assert result["initial_possible"]["stress_single_ring"] == 3
    assert result["totals"]["stress_single_ring"] == {"review": 4}


@pytest.mark.parametrize(
    "change", ["order", "duplicate", "trace", "decision", "unmask", "synthetic", "rename", "split"]
)
def test_self_consistent_receipt_digest_does_not_bypass_static_reconstruction(change):
    measurements = _fixture()
    rows = measurements["cases"]
    if change == "order":
        rows.reverse()
    elif change == "duplicate":
        rows[0] = rows[1]
    elif change == "trace":
        rows[0]["local"] = [dict(shared_pins=True)]
    elif change == "decision":
        rows[0]["decision"] = "possible_lineage"
    elif change == "unmask":
        rows[0]["private_graph"] = "unexpected"
    elif change == "synthetic":
        rows[-1].update(local=[], **g.classify(False, False, []))
    elif change == "rename":
        rows[0].update(**g.classify(False, False, []))
    else:
        measurements["verified"]["PWR05"]["dev"] = False
    with pytest.raises(ValueError):
        d.audit(d._receipt(IMAGE, measurements))


def test_manual_review_cannot_be_bypassed_by_metadata_edits():
    data = d._receipt(IMAGE, _fixture())
    for mutation in (
        dict(automatic_merge=True),
        dict(invariance_checks=0),
        dict(review_queue=[]),
        dict(image="latest"),
        dict(seed=10),
        dict(totals={}),
        dict(scope="holdout"),
    ):
        with pytest.raises(ValueError):
            d.audit(data | mutation)


def test_immutable_engine_required_before_cache_or_subprocess(monkeypatch):
    monkeypatch.setattr(d, "_bundle", lambda *_: pytest.fail("unexpected cache access"))
    with pytest.raises(ValueError):
        d.measure(Path("."), Path("."), "kicad:latest")
    with pytest.raises(ValueError):
        d._read_xml("not-approved", {})


def test_container_is_local_unprivileged_and_does_not_mount_a_design(monkeypatch):
    recorded = _fixture()

    def run(cmd, *, input, capture_output, timeout):
        assert input == b"fixture" and capture_output and timeout == 200
        assert "--read-only" in cmd and "--pull=never" in cmd
        for key, value in (
            ("--network", "none"),
            ("--user", "65532:65532"),
            ("--cpus", "1"),
            ("--security-opt", "no-new-privileges:true"),
            ("--cap-drop", "ALL"),
        ):
            assert cmd[cmd.index(key) + 1] == value
        mounts = [cmd[i + 1] for i, v in enumerate(cmd) if v == "-v"]
        assert len(mounts) == 2 and all(name.endswith(".py:ro") for name in mounts)
        return SimpleNamespace(returncode=0, stdout=canonical(recorded))

    monkeypatch.setattr(d, "_bundle", lambda *_: b"fixture")
    monkeypatch.setattr(d.subprocess, "run", run)
    assert d.measure(Path("."), Path("."), IMAGE) == d._receipt(IMAGE, recorded)
