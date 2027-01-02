"""Cross-study checks deliberately keep unlike trial units apart."""

from copy import deepcopy
from pathlib import Path

import pytest

from copperloop.blind.workorder import parse
from copperloop.evidence import cohorts, index, page

ROOT = Path(__file__).resolve().parents[1] / "docs/evaluation"


def read(k):
    return parse((ROOT / k).read_bytes())


@pytest.fixture(scope="module")
def report():
    return index.load(ROOT)


def test_counts_agree_for_session_and_product_units(report):
    exp = report["experiments"]
    assert (exp["primary_attempts"], exp["historical_deliveries"]) == (96, 59)
    expected = {
        "initial": (8, 4, 1, 10, 4),
        "20000": (8, 6, 0, 9, 0),
        "40000": (15, 8, 2, 17, 0),
        "80000": (18, 8, 3, 20, 0),
    }
    for k, v in expected.items():
        s = exp["strata"][k]["totals"]
        assert [
            s[t]
            for t in ("passed", "any_groups", "all_groups", "shadow_passed", "missing_requests")
        ] == list(v)
        assert s["attempts"] == 24 and s["groups"] == 8
        assert s["pass_at_1"] == s["passed"] / 24 and s["ceiling"] == s["shadow_passed"] / 24
        assert s["reasons"].get("electrical_failure", 0) == 0
    assert exp["controls"]["totals"]["reasons"] == {"electrical_failure": 12}
    assert exp["controls"]["totals"]["reported_tokens"] is None
    assert exp["pairs"][1]["overall"] == dict(
        pairs=24, both=12, neither=3, gained=6, lost=3, gained_above_old_limit=1
    )
    assert report["public_calibration"]["paired"] == 3
    assert report["public_calibration"]["missing"] == 7
    assert report["development"]["v51"]["statuses"]["disputed"] == 1
    assert report["development"]["v56"]["confirmed"] == 16
    assert report["development"]["v57"]["fresh_native"] == 0


def test_events_do_not_inflate_schema_rejects(report):
    s = index.detail(report, "s13")
    assert s["events"][0]["action"] == "preview_design"
    assert s["previews"] == 0 and not s["delivered"]
    s = index.detail(report, "s19")
    assert s["tokens_observed"] == 100 + 11720 + 12251 + 3725 and s["output_tokens"] is None
    assert s["missing_requests"] == 1
    assert report["experiments"]["strata"]["initial"]["totals"]["reported_tokens_per_pass"] is None
    assert index.detail(report, "s02")["primary"] == "runtime_error"
    assert index.detail(report, "s02")["shadow"] == "pass"
    assert index.detail(report, "s05")["stratum"] == "controls"
    with pytest.raises(ValueError, match="unknown_session"):
        index.detail(report, "../../private")


@pytest.mark.parametrize(
    "reason",
    ["missing", "repeat", "swap", "label", "native", "duplicate", "cap", "preview", "arm", "usage"],
)
def test_missing_inconsistent_and_misbound_receipts(reason):
    a, b, c = [read(f"v{n}/summary.json") for n in (34, 35, 36)]
    if reason == "missing":
        b["trials"].pop()
    elif reason == "repeat":
        b["trials"][0]["repeat"] = 9
    elif reason == "duplicate":
        c["pairs"].append(c["pairs"][0])
    elif reason == "swap":
        c["pairs"][0]["delivery"] = c["pairs"][1]["delivery"]
    elif reason == "native":
        c["pairs"][0]["native"] = "e" * 64
    elif reason == "label":
        c["pairs"][0]["original"] = "pass"
    elif reason == "cap":
        b["trials"][0]["cap"] = 1
    elif reason == "arm":
        b["trials"][0]["arm"] = "fixed"
    elif reason == "usage":
        a["trials"][0]["input_tokens"] += 1
    else:
        a["trials"][0]["previews"] += 1
    with pytest.raises((ValueError, KeyError)):
        cohorts.reduce(a, b, c)


@pytest.mark.parametrize(
    "kind", ["partial", "empty", "duplicated", "boolean", "missing", "runtime"]
)
def test_external_controls_fail_closed(kind):
    frames = [read(n) for n in index.PUBLIC]
    task = frames[0]["results"][0]
    if kind == "partial":
        task["runs"][1]["matched"] = True
    elif kind == "empty":
        task["runs"].pop()
    elif kind == "duplicated":
        task["task"] = frames[1]["results"][1]["task"]
    elif kind == "boolean":
        task["runs"][0]["reward"] = False
    elif kind == "missing":
        frames[1]["results"].pop()
    elif kind == "runtime":
        frames[1]["runtime_user"] = "other"
    with pytest.raises(ValueError):
        index.external(frames)


def test_only_paired_caps(report):
    entries = report["experiments"]["strata"]
    with pytest.raises(ValueError, match="not_paired"):
        cohorts.paired(entries["initial"], entries["40000"])
    with pytest.raises(ValueError, match="not_paired"):
        cohorts.paired(entries["40000"], entries["20000"])


def test_no_stale_report(report, tmp_path):
    p = tmp_path / "v59"
    p.mkdir()
    (p / "index.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="index_lock"):
        index.load(tmp_path)
    for name in (*index.INPUTS, "v59/index.json"):
        target = tmp_path / name
        target.parent.mkdir(exist_ok=True)
        target.write_bytes((ROOT / name).read_bytes())
    (tmp_path / "external/first-three.json").write_bytes(b"{}")
    with pytest.raises(ValueError, match="changed_source"):
        index.load(tmp_path)
    r = deepcopy(report)
    r["message"] = "</script><script>alert(1)</script>"
    html = page.render(r)
    assert html.count("</script>") == 2 and "default-src 'none'" in html
    assert "__DATA__" not in html and "<script src=" not in html
