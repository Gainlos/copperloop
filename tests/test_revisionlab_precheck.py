"""Synthetic host observations and their hand-off to the revision participant."""

from copy import deepcopy
from uuid import UUID

import pytest
from sexpdata import loads

from copperloop.revisionlab import participant, precheck

SNAPSHOT = "abcdef01" * 8
BUCKETS = ("violations", "unconnected_items", "schematic_parity")


def uid(index):
    return str(UUID(int=index, version=4))


def trace(tag, index, net):
    return f'({tag} (uuid "{uid(index)}") (net "{net}"))'


def footprint(ref, index, pad):
    return (
        f'(footprint "synthetic" (uuid "{uid(index)}")'
        f' (property "Value" "probe") (property "Reference" "{ref}")'
        f' (pad "1" smd rect (net "GND") (uuid "{uid(pad)}")))'
    )


def board(*objects):
    return loads("(kicad_pcb " + " ".join(objects) + ")")


@pytest.mark.parametrize(
    "job,sources",
    [
        ("PWR05-pull", ["/SCL"]),
        ("CTL01-pull", ["Net-(U3-GPIO9)"]),
        ("PWR10-cc", ["/CC1", "/CC2"]),
        ("CTL01-cc", ["Net-(J1-CC1)", "Net-(J1-CC2)"]),
    ],
)
def test_labels_follow_new_objects_not_shared_net_or_order(job, sources):
    old = [trace("via", 1, sources[0]), trace("segment", 2, "old"), footprint("J1", 3, 4)]
    added, expected = [], {}
    for i, source in enumerate(sources):
        n = (i + 1) * 10
        added += [
            trace("via", n, source),
            trace("segment", n + 1, f"/PROBE{i}"),
            footprint(f"R{701 + i * 2}", n + 2, n + 3),
            footprint(f"R{702 + i * 2}", n + 4, n + 5),
            footprint(f"TP{701 + i}", n + 6, n + 7),
        ]
        expected.update({uid(k): i for k in range(n, n + 8)})
    assert precheck.labels(job, board(*reversed(old + added)), board(*old)) == expected


@pytest.mark.parametrize(
    "new",
    [
        trace("via", 2, "/PROBE1"),
        trace("segment", 1, "/CC2"),
        footprint("TP702", 3, 2),
        footprint("R701", 3, 3),
        trace("segment", 4, "GND"),
        trace("via", 4, "/PROBE2"),
        footprint("TP703", 5, 6),
        f'(via (uuid "{uid(7)}"))',
        f'(footprint "fake" (uuid "{uid(8)}"))',
    ],
)
def test_labels_reject_collisions_and_unmapped_additions(new):
    existing = footprint("J1", 1, 2)
    with pytest.raises(ValueError):
        precheck.labels("PWR10-cc", board(existing, new), board(existing))


def test_labels_reject_ambiguous_original_even_when_candidate_is_unique():
    obj = trace("via", 1, "/CC1")
    with pytest.raises(ValueError):
        precheck.labels("PWR10-cc", board(obj), board(obj, footprint("J1", 2, 1)))


@pytest.mark.parametrize("replacement", [trace("segment", 2, "/CC2"), footprint("R702", 3, 2)])
def test_removed_original_pad_cannot_be_reassigned(replacement):
    with pytest.raises(ValueError):
        precheck.labels("PWR10-cc", board(replacement), board(footprint("J1", 1, 2)))


def drc(*rows, bucket="violations"):
    return {key: list(rows) if key == bucket else [] for key in BUCKETS}


def row(rule, *indices, severity="error"):
    return dict(
        type=rule,
        severity=severity,
        description="private diagnostics",
        items=[
            dict(uuid=uid(i), description="private object", pos=dict(x=5, y=6)) for i in indices
        ],
    )


@pytest.mark.parametrize(
    "malformed",
    [
        None,
        {},
        {"severity": "error"},
        {"severity": "error", "type": "", "items": []},
        {"severity": "error", "type": "clearance", "items": {}},
        {"severity": "error", "type": "clearance", "items": [{}]},
        {"severity": "error", "type": "clearance", "items": [{"uuid": ""}]},
        {"severity": "error", "type": "clearance", "items": [{"uuid": 1}]},
    ],
)
def test_fabricated_error_cannot_be_treated_as_unknown_or_localized(malformed):
    with pytest.raises(ValueError):
        precheck.reduce_issues(drc(), drc(malformed), {})


@pytest.mark.parametrize("bucket", BUCKETS)
def test_missing_or_invalid_diagnostic_section_cannot_report_clean(bucket):
    report = drc()
    del report[bucket]
    for malformed in (report, report | {bucket: {}}):
        with pytest.raises(ValueError):
            precheck.reduce_issues(drc(), malformed, {})


@pytest.mark.parametrize("bucket", BUCKETS)
def test_baseline_errors_fail_closed_without_delta_subtraction(bucket):
    before = drc(row("unconnected_items", 1), bucket=bucket)
    for after in (drc(), before):
        with pytest.raises(ValueError, match="baseline_error"):
            precheck.reduce_issues(before, after, {})


@pytest.mark.parametrize("severity", ["warning", "ignore", "exclusion"])
def test_no_errors_means_no_affected_channel(severity):
    report = drc(row("shorting_items", 1, severity=severity))
    issues = precheck.reduce_issues(report, report, {uid(1): 0})
    assert issues == []
    assert precheck.public(SNAPSHOT, issues) == {
        "snapshot": SNAPSHOT,
        "status": "complete",
        "checks": {"open": "pass", "short": "pass", "clearance": "pass"},
        "affected": [],
        "other": False,
    }


@pytest.mark.parametrize("severity", ["ERROR", "errror", "", None, 0])
@pytest.mark.parametrize("baseline", [True, False])
def test_invalid_severity_is_never_silently_skipped(severity, baseline):
    forged = drc(row("clearance", 1, severity=severity), bucket="schematic_parity")
    before, after = (forged, drc()) if baseline else (drc(), forged)
    with pytest.raises(ValueError):
        precheck.reduce_issues(before, after, {uid(1): 0})


@pytest.mark.parametrize(
    "kind,rule",
    [
        ("open", "unconnected_items"),
        ("short", "tracks_crossing"),
        ("short", "shorting_items"),
        ("short", "solder_mask_bridge"),
        ("clearance", "hole_clearance"),
        ("clearance", "clearance"),
        ("clearance", "pth_inside_courtyard"),
        ("clearance", "npth_inside_courtyard"),
        ("clearance", "courtyards_overlap"),
        ("other", "synthetic_unknown"),
    ],
)
def test_report_only_discloses_coarse_checks_and_deduplicated_channels(kind, rule):
    owner = {uid(1): 0, uid(2): 1, uid(3): 1}
    issues = precheck.reduce_issues(drc(), drc(row(rule, 2, 3, 4, 1, 1)), owner)
    assert issues == [dict(kind=kind, rule=rule, affected=[0, 1])]
    checks = {k: "fail" if k == kind else "pass" for k in ("open", "short", "clearance")}
    report = precheck.public(SNAPSHOT, issues)
    assert report == dict(
        snapshot=SNAPSHOT, status="complete", checks=checks, affected=[0, 1], other=kind == "other"
    )


def test_all_buckets_mixed_diagnostics_retain_multiplicity_but_order_is_irrelevant():
    report = drc(row("tracks_crossing", 1), row("clearance", 2), row("clearance", 2))
    report["unconnected_items"] = [row("unconnected_items", 3)]
    report["schematic_parity"] = [row("synthetic_unknown", 2)]
    owner = {uid(1): 1, uid(2): 0}
    original = deepcopy(report)
    issues = precheck.reduce_issues(drc(), report, owner)
    assert report == original
    assert len(issues) == 5
    assert issues.count(dict(kind="clearance", rule="clearance", affected=[0])) == 2
    assert dict(kind="open", rule="unconnected_items", affected=[]) in issues
    report["violations"].reverse()
    assert issues == precheck.reduce_issues(drc(), report, owner)
    public = precheck.public(SNAPSHOT, issues)
    assert public["checks"] == {"open": "fail", "short": "fail", "clearance": "fail"}
    assert public["other"] is True and public["affected"] == [0, 1]


@pytest.mark.parametrize(
    "snapshot", ["", "A" * 64, "g" * 64, "0" * 63, "0" * 65, SNAPSHOT + "\n", None]
)
def test_public_rejects_noncanonical_snapshot(snapshot):
    with pytest.raises(ValueError):
        precheck.public(snapshot, [])


@pytest.mark.parametrize(
    "changes",
    [
        dict(kind="other"),
        dict(kind="open"),
        dict(kind="mock"),
        dict(rule=""),
        dict(description="private"),
        dict(rule="invented"),
        dict(rule="unconnected_items"),
        dict(affected=[True]),
        dict(affected=[0.0]),
        dict(affected=[-1]),
        dict(affected=[1, 0]),
        dict(affected=[0, 0]),
        dict(affected=(0,)),
    ],
)
def test_public_rejects_forged_diagnostic(changes):
    issue = dict(kind="short", rule="tracks_crossing", affected=[0])
    with pytest.raises(ValueError):
        precheck.public(SNAPSHOT, [issue | changes])


def channel(x):
    return dict(
        origin=[x, 90, 0],
        tap=[x - 2, 90],
        sign=1,
        bends=[],
        via=False,
        stub=None,
        series_k=220,
        shunt_k=820,
    )


def revise(monkeypatch, *errors, plan=None):
    channels = [channel(110), channel(130)]
    issues = precheck.reduce_issues(drc(), drc(*errors), {uid(1): 0, uid(2): 1})
    report = precheck.public(SNAPSHOT, issues)
    requests = []

    def ask(tool, params):
        requests.append((tool, params))
        if tool == "draft":
            return dict(mode="revise", snapshot=SNAPSHOT, channels=deepcopy(channels))
        assert tool == "preflight"
        return report

    def solve(_):
        assert plan is not None, "unexpected search despite incomplete evidence"
        return dict(channels=plan, status="proposed", pairs=1, steps=2)

    monkeypatch.setattr(participant.search, "solve", solve)
    decision = participant.solve(ask)
    assert requests == [("draft", {}), ("preflight", {"snapshot": SNAPSHOT})]
    return decision


@pytest.mark.parametrize(
    "errors,reason",
    [
        ([row("unconnected_items", 99)], "unlocalized"),
        ([row("clearance")], "unlocalized"),
        ([row("synthetic_unknown")], "other_diagnostics"),
        ([row("synthetic_unknown", 1)], "other_diagnostics"),
        ([row("shorting_items", 1), row("clearance", 99)], "other_diagnostics"),
        ([row("shorting_items", 1), row("synthetic_unknown", 2)], "other_diagnostics"),
    ],
)
def test_revise_only_located_known_faults(monkeypatch, errors, reason):
    result = revise(monkeypatch, *errors)
    assert result["status"] == "declined" and result["channels"] is None
    assert result["reason"] == reason


def test_real_public_payload_authorizes_geometry_only_for_affected_channel(monkeypatch):
    fresh = [channel(115), channel(135) | dict(series_k=100, shunt_k=120)]
    result = revise(monkeypatch, row("hole_clearance", 2, 99), plan=fresh)
    assert result["status"] == "revised"
    assert result["channels"] == [channel(110), channel(135)]
