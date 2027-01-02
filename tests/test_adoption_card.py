"""Synthetic inspection packets. No CAD/project inputs and no browser required."""

from copy import deepcopy
from html.parser import HTMLParser

import pytest

from copperloop.adoption.card import render

TOKEN = "a1b2" * 16
DIGEST = "b3a4" * 16
SENSITIVE = '/private/secret/<script>alert("example")</script>'


def packet(count=1, clock=True, issues=()):
    cost = [count, clock]
    action = {(0, False): "keep", (0, True): "timing"}.get(
        (count, clock), "joint" if clock else "resistors"
    )
    task = "PWR10-cc-3"
    start = dict(wait_ns=8000, window_ns=24000, gap_ns=2000, reads=2, ron_k=1, hold_pf=24)
    end = start | dict(wait_ns=2000, window_ns=56000, reads=1) if clock else start.copy()
    before = dict(status="failed", max_error=0.051234, max_kick=0.0021)
    after = dict(status="pass", max_error=0.038123, max_kick=0.0019)
    edits = [
        dict(ref="R703", field="series_k", before_k=220, after_k=180),
        dict(ref="R704", field="shunt_k", before_k=1200, after_k=820),
    ][:count]
    unchanged = action == "keep"
    ev = dict(
        order=task,
        job="PWR10-cc",
        active=1,
        policy=SENSITIVE,
        image=SENSITIVE,
        eligible=not issues,
        issues=list(issues),
        before=after.copy() if unchanged else before,
        after=after,
        action=action,
        cost=cost,
        minimum=cost.copy(),
        scope=dict(passed=True, changes=edits, files=[{"path": SENSITIVE}]),
        start=start,
        proposed=end,
        native=DIGEST,
        boards=1 + int(count > 0),
        fixtures=1 + int(not unchanged),
    )
    return dict(
        task=task,
        status="blocked" if issues else "retained" if unchanged else "pending",
        approval_sha256=None if unchanged else TOKEN,
        expires=None if unchanged else 1704067200,
        blockers=["candidate_issues"] if issues else [],
        evidence=ev,
        package_sha256=DIGEST,
        changes=dict(project_files=[SENSITIVE] if count else [], fixture_changed=not unchanged),
    )


class ReviewParser(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.tags = []
        self.content = []
        self.feed(html)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append(tag)
        for key, value in attrs:
            assert not key.startswith("on")
            assert key not in ("href", "src", "srcset", "action", "formaction")
            if key == "http-equiv":
                assert value == "Content-Security-Policy"

    def handle_data(self, data):
        self.content.append(data)


def text(item):
    page = render(item)
    assert all(marker not in page for marker in ("secret", "/private", "<script", "alert("))
    return " ".join(ReviewParser(page).content)


def test_offline_static_document_uses_only_selected_fields_and_preserves_packet():
    item = packet()
    original = deepcopy(item)
    page = render(item)
    assert render(item) == page and item == original
    doc = ReviewParser(page)
    assert not {
        "script",
        "button",
        "a",
        "audio",
        "video",
        "form",
        "iframe",
        "input",
        "object",
        "img",
        "link",
    } & set(doc.tags)
    assert "default-src 'none'" in page and "form-action 'none'" in page
    assert "url(" not in page and "@import" not in page and "http://" not in page
    assert 'lang="zh-CN"' in page and "width=device-width" in page
    assert "@media print" in page and "max-width:720px" in page
    assert doc.tags.count("table") == 3 and doc.tags.count("time") == 1
    visible = text(item)
    for word in (
        "PWR10-cc-3",
        "第 2 通道",
        "待人工决定",
        "保持电容 24 pF",
        "开关电阻 1 kΩ",
        "8 µs",
        "24 µs",
        "2 次",
        "2 µs",
        "56 µs",
        "1 次",
        "R703",
        "220 kΩ",
        "180 kΩ",
        "验收结论",
        "未通过",
        "通过",
        "5.1234%",
        "3.8123%",
        "0.21%",
        "0.19%",
        "2024-01-01 08:00:00",
        "UTC+08:00",
        "审批指纹",
        TOKEN,
        "不证明审批人身份",
    ):
        assert word in visible
    assert visible.count("58 µs") == 2
    assert DIGEST not in visible and "R704" not in visible


@pytest.mark.parametrize(
    "count,clock,label",
    [
        (1, True, "更换电阻并调整时序"),
        (2, False, "仅更换电阻"),
        (0, True, "仅调整采样时序"),
        (0, False, "工程与时序均无改动"),
    ],
)
def test_actions_and_minimum(count, clock, label):
    visible = text(packet(count, clock))
    assert label in visible and f"最少改动　更换 {count} 个电阻" in visible
    assert ("R703" in visible) == (count > 0) and ("R704" in visible) == (count == 2)
    if not count and not clock:
        assert "沿用原方案" in visible and "原包摘要" in visible and "截止时间" not in visible
        assert TOKEN not in visible and DIGEST in visible
    else:
        assert TOKEN in visible and DIGEST not in visible


def test_first_channel_and_pull_timing():
    item = packet(0, True)
    ev = item["evidence"]
    item["task"] = ev["order"] = "CTL01-pull-0"
    ev["job"] = "CTL01-pull"
    ev["active"] = 0
    ev["start"].update(wait_ns=2000, window_ns=23000, reads=1, hold_pf=2)
    ev["proposed"].update(wait_ns=5000, window_ns=9000, reads=2, hold_pf=2)
    visible = text(item)
    assert "第 1 通道" in visible and "保持电容 2 pF" in visible
    assert "无电阻更换" in visible and visible.count("25 µs") == 2


def test_unresolved_missing_samples_grid_reason_and_hidden_untrusted_reasons():
    item = packet(issues=("candidate_unresolved", "no_solution_in_grid", SENSITIVE))
    item["evidence"].update(after=dict(status="unresolved"), minimum=None)
    visible = text(item)
    for word in ("已阻断", "尚未确定", "无可行解", "未决", "未提供", "请检查宿主记录"):
        assert word in visible
    assert "待人工决定" not in visible and "沿用原方案" not in visible


def test_blocked_without_change_has_no_approval():
    item = packet(0, False, issues=("starting_evidence", "candidate_failed"))
    item["evidence"]["after"] = {"status": "failed"}
    visible = text(item)
    assert "已阻断" in visible and "原方案的复核证据" in visible
    assert "提案未通过验收" in visible and "未签发审批凭证" in visible
    assert "审批指纹" not in visible and "沿用原方案" not in visible


def test_cost_mismatch_despite_success_is_visible():
    item = packet(2, True, issues=("unnecessary_change",))
    item["evidence"]["minimum"] = [1, False]
    visible = text(item)
    assert "不符合最少改动要求" in visible
    assert "本次方案　更换 2 个电阻，调整时序" in visible
    assert "最少改动　更换 1 个电阻，保留时序" in visible


def test_rounding_cannot_hide_threshold_crossing():
    item = packet()
    item["evidence"]["before"].update(max_error=0.05000000001, max_kick=0.002000000001)
    item["evidence"]["after"].update(max_error=0.04999999999, max_kick=0.001999999999)
    visible = text(item)
    assert all(test in visible for test in ("> 5%", "< 5%", "> 0.2%", "< 0.2%"))


@pytest.mark.parametrize(
    "path,value",
    [
        (("task",), SENSITIVE),
        (("status",), SENSITIVE),
        (("approval_sha256",), SENSITIVE),
        (("approval_sha256",), None),
        (("expires",), False),
        (("expires",), 10**100),
        (("evidence", "order"), "PWR10-cc-0"),
        (("evidence", "active"), False),
        (("evidence", "eligible"), 1),
        (("evidence", "issues"), [SENSITIVE]),
        (("evidence", "start", "reads"), True),
        (("evidence", "proposed", "wait_ns"), SENSITIVE),
        (("evidence", "scope", "changes", 0, "ref"), "R701"),
        (("evidence", "scope", "changes", 0, "ref"), SENSITIVE),
        (("evidence", "scope", "changes", 0, "after_k"), SENSITIVE),
        (("evidence", "cost"), [2, True]),
        (("evidence", "minimum"), None),
        (("evidence", "after", "status"), "unresolved"),
        (("evidence", "after", "max_error"), float("nan")),
    ],
)
def test_malformed_packet_cannot_be_rendered_as_pending_or_echo_input(path, value):
    item = packet()
    obj = item
    for key in path[:-1]:
        obj = obj[key]
    obj[path[-1]] = value
    with pytest.raises(ValueError, match="^invalid_review_packet$"):
        render(item)
