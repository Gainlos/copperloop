"""Render a print-friendly Chinese review sheet from a v64 inspection.

This is a read-only view of the stage result, never a source of approval.
It does not open files or include filenames, raw diagnostics or private paths.
"""

import math
import re
from datetime import datetime, timedelta, timezone
from html import escape

_STATES = {"pending": "待人工决定", "blocked": "已阻断", "retained": "沿用原方案"}
_RESULTS = {"pass": "通过", "failed": "未通过", "unresolved": "未决"}
_ACTIONS = {
    "joint": "更换电阻并调整时序",
    "timing": "仅调整采样时序",
    "resistors": "仅更换电阻",
    "keep": "工程与时序均无改动",
}
_REASONS = {
    "starting_evidence": "原方案的复核证据未确认，或与既有基准不符。",
    "candidate_failed": "提案未通过验收。",
    "candidate_unresolved": "提案的核验结果尚未确定。",
    "no_solution_in_grid": "限定的元件与时序组合中没有可行解。",
    "unnecessary_change": "本次修改不符合最少改动要求。",
    "candidate_issues": "复核发现未解决的问题。",
    "unchanged": "没有可供审批的改动。",
}

_CSS = """
*{box-sizing:border-box}
body{margin:0;background:#eef2f1;color:#172f32;font:15px/1.55 system-ui,"PingFang SC","Microsoft YaHei",sans-serif;
 overflow-wrap:anywhere;font-variant-numeric:tabular-nums}
main{max-width:890px;margin:32px auto;background:white;padding:32px 40px;border-top:5px solid #086756}
header,.brand,.title,.meta,h2{display:flex;flex-wrap:wrap;align-items:center;gap:8px 14px}
header,.title{justify-content:space-between}
header,.muted,small,footer{color:#516668;font-size:13px}
.brand{font-size:17px;font-weight:750;color:#086756;gap:9px}
.mark{width:20px;height:14px;border:3px solid;border-radius:4px 10px;transform:skew(-16deg)}
.title{margin:22px 0 6px}
h1,h2,h3,p{margin:0}h1{font-size:28px;letter-spacing:.02em}
.status{font-size:14px;font-weight:bold;border:1px solid;border-radius:20px;padding:4px 13px;color:#086756}
.blocked .status,.blocked .summary,.fail{color:#913408}
.summary{margin-top:20px;padding:15px 18px;border-left:3px solid;background:#f0f7f5;color:#095748}
.blocked .summary{background:#fff4ec}
.summary b{font-size:18px}
ul{padding-left:1.25em;margin:7px 0 0}
section,aside,footer{break-inside:avoid}
section{margin-top:24px}
h2{font-size:17px;margin:0 0 10px;gap:10px}
h2 span{color:#086756;font:600 13px ui-monospace,monospace}
table{width:100%;border-collapse:collapse;table-layout:fixed}
th,td{padding:8px 10px;text-align:right;font-size:14px;border-bottom:1px solid #dbe5e3}
th:first-child{text-align:left;width:39%}
thead th{background:#f0f4f3;color:#41595b;font-weight:500}
tbody th{font-weight:500}td:last-child{font-weight:700}
.ok{color:#086756}
section p{margin-top:9px}
.split{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:26px}
aside{margin-top:24px;padding:16px 18px;border:1px solid #b7cdca}
code{display:block;color:#203f45;font:14px/1.55 ui-monospace,monospace;word-break:break-all;margin:5px 0}
footer{margin-top:14px}
@media screen and (max-width:720px){
 main{padding:20px 16px;margin:0}h1{font-size:23px}.split{display:block}
 th,td{padding:7px 4px;font-size:13px}.summary,aside{padding:12px}
 .meta{gap:4px 10px}th:first-child{width:36%}
}
@page{size:A4;margin:13mm}
@media print{
 body{font-size:10pt;background:white;color:black}main{margin:0;padding:10px 0 0;max-width:none}
 .title,section,aside,.summary{margin-top:14px}
 h1{font-size:20pt}h2,.summary b{font-size:12pt}th,td,code{font-size:10pt;padding:5px}
 header,.muted,small,footer{font-size:9pt;color:#293839}
 .summary,aside{padding:10px 12px}h2{margin-bottom:5px}.split{gap:19px}
}
"""


def _need(condition):
    if not condition:
        raise ValueError("invalid_review_packet")


def _integer(value, low=1, high=1_000_000):
    _need(type(value) is int and low <= value <= high)
    return value


def _cost(value):
    _need(type(value) is list and len(value) == 2 and type(value[1]) is bool)
    return _integer(value[0], 0, 2), value[1]


def _describe(cost):
    count, timing = cost
    return f"更换 {count} 个电阻，" + ("调整时序" if timing else "保留时序")


def _clock(schedule):
    wait, window, gap = (_integer(schedule[k]) for k in ("wait_ns", "window_ns", "gap_ns"))
    reads = _integer(schedule["reads"], high=2)
    end = wait + reads * window + (reads - 1) * gap
    return (
        f"{wait / 1000:g} µs",
        f"{window / 1000:g} µs",
        f"{reads} 次",
        f"{end / 1000:g} µs",
    )


def _percent(item, name, limit):
    if name not in item:
        return "未提供"
    v = item[name]
    _need(type(v) in (int, float) and 0 <= v <= 1e6 and math.isfinite(v))
    # Rounding a value just above a limit must not imply equality.
    pct = round(v * 100, 4)
    if pct == limit * 100 and v != limit:
        return ("> " if v > limit else "< ") + f"{limit * 100:g}%"
    if pct == 0 and v > 0:
        return "< 0.0001%"
    return f"{pct:.4f}".rstrip("0").rstrip(".") + "%"


def _table(label, rows):
    body = []
    for title, left, right in rows:
        cells = []
        for value in (left, right):
            tone = "ok" if value == "通过" else "fail" if value in ("未通过", "未决") else ""
            cells.append(f'<td class="{tone}">{escape(value)}</td>')
        body.append(f'<tr><th scope="row">{escape(title)}</th>{"".join(cells)}</tr>')
    return (
        f'<table aria-label="{label}"><thead><tr><th scope="col">{label}</th>'
        '<th scope="col">原方案</th><th scope="col">提案</th></tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table>"
    )


def _parts(ev, actual):
    scope = ev["scope"]
    edits = scope["changes"]
    _need(scope["passed"] is True and type(edits) is list and len(edits) == actual[0])
    if not edits:
        return "<p>工程文件保持不变，无电阻更换。</p>"
    rows = []
    fields = {"series_k": (0, "串联"), "shunt_k": (1, "下拉")}
    seen = set()
    for edit in edits:
        n, role = fields[edit["field"]]
        ref = f"R{701 + 2 * ev['active'] + n}"
        _need(edit["ref"] == ref and ref not in seen)
        seen.add(ref)
        start, end = (_integer(edit[k]) for k in ("before_k", "after_k"))
        _need(start != end)
        rows.append((f"{ref} · {role}", f"{start} kΩ", f"{end} kΩ"))
    return _table("位号", rows)


def _fingerprint(packet):
    token = packet["approval_sha256"]
    expiry = packet["expires"]
    if token is None:
        _need(expiry is None and packet["status"] != "pending")
        token = packet["package_sha256"]
        label = "原包摘要"
        deadline = "没有可审批的变更，未签发审批凭证。"
    else:
        _need(packet["status"] != "retained" and type(expiry) is int)
        local = datetime.fromtimestamp(expiry, timezone(timedelta(hours=8)))
        label = "审批指纹"
        deadline = (
            f'截止时间 <time datetime="{local.isoformat()}">{local:%Y-%m-%d %H:%M:%S}</time>'
            "（UTC+08:00），到时失效。"
        )
    _need(type(token) is str and re.fullmatch("[a-f0-9]{64}", token))
    return f"<aside><b>{label} · SHA-256</b><code>{token}</code><p>{deadline}</p></aside>"


def _review(packet):
    ev = packet["evidence"]
    task = packet["task"]
    state = packet["status"]
    _need(
        type(task) is str
        and re.fullmatch(r"[A-Z0-9]{2,10}-(?:cc|pull)-[0-9]{1,2}", task)
        and task == ev["order"]
        and task.rsplit("-", 1)[0] == ev["job"]
    )
    _need(state in _STATES and ev["eligible"] is (state != "blocked"))
    active = _integer(ev["active"], 0, 1)
    issues, blockers = ev["issues"], packet["blockers"]
    _need(
        type(issues) is list
        and type(blockers) is list
        and bool(issues or blockers) == (state == "blocked")
    )
    causes = issues or blockers
    warning = ""
    if causes:
        warning = (
            "<ul>"
            + "".join(
                f"<li>{_REASONS.get(code, '有未解决的核验问题，请检查宿主记录。')}</li>"
                for code in causes
            )
            + "</ul>"
        )

    start, end = ev["start"], ev["proposed"]
    old, new = _clock(start), _clock(end)
    hold, ron, gap = (_integer(start[k]) for k in ("hold_pf", "ron_k", "gap_ns"))
    _need(all(start[k] == end[k] for k in ("hold_pf", "ron_k", "gap_ns")))
    timing = _table(
        "采样参数", zip(("等待", "单次读窗", "读取次数", "末次读取"), old, new, strict=True)
    )
    actual = _cost(ev["cost"])
    minimum = _cost(ev["minimum"]) if ev["minimum"] is not None else None
    action = (
        ("joint" if actual[0] else "timing")
        if actual[1]
        else ("resistors" if actual[0] else "keep")
    )
    _need(ev["action"] == action and actual[1] == (start != end))
    _need((packet["approval_sha256"] is None) == (action == "keep"))
    parts = _parts(ev, actual)
    limit = "限定网格内无可行解" if minimum is None else _describe(minimum)
    first, last = ev["before"], ev["after"]
    if state != "blocked":
        _need(last["status"] == "pass" and minimum == actual)
    samples = (first, last)
    metrics = _table(
        "指标与上限",
        [
            ("验收结论", *(_RESULTS[x["status"]] for x in samples)),
            ("读数误差 ≤ 5%", *(_percent(x, "max_error", 0.05) for x in samples)),
            ("原线偏差 ≤ 0.2%", *(_percent(x, "max_kick", 0.002) for x in samples)),
        ],
    )
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{task} · 采样仪更换复核单</title><style>{_CSS}</style></head>
<body><main class="{state}">
<header><div class="brand"><span class="mark" aria-hidden="true"></span>CopperLoop</div>
<span>工程与仪器配置 · 离线复核</span></header>
<div class="title"><h1>采样仪更换复核单</h1><span class="status">生成时 · {_STATES[state]}</span></div>
<div class="meta"><strong>{task}</strong><span>第 {active + 1} 通道</span>
<span>保持电容 {hold} pF</span><span>开关电阻 {ron} kΩ</span></div>
<div class="summary"><b>{_ACTIONS[action]}</b>{warning}
<p>本次方案　{_describe(actual)}</p><p>最少改动　{limit}</p></div>
<section><h2><span>01</span>仿真与验收</h2>{metrics}
<p class="muted">读数误差取末次读数与探针稳态值之差。原线偏差只取各读窗末端，含弃读。两项均按各自信号摆幅归一，显示最差工况。</p></section>
<div class="split"><section><h2><span>02</span>采样时序</h2>{timing}
<p class="muted">读取两次时丢弃首次结果，两次读窗间隔 {gap / 1000:g} µs。</p></section>
<section><h2><span>03</span>工程变更</h2>{parts}
<p class="muted">只允许更换目标通道的电阻。先比较更换件数，再优先保留原时序。最少改动仅限本工单的离散选项。</p></section></div>
{_fingerprint(packet)}
<footer>本页仅供复核，不能批准或拒绝。指纹仅用于核对内容，不证明审批人身份。请在宿主核对外存指纹并重新验算。仿真结果不代表实物放行。</footer>
</main></body></html>"""


def render(packet: dict) -> str:
    """Render only selected fields. Never interpolate arbitrary evidence or paths."""
    try:
        return _review(packet)
    except (ValueError, TypeError, KeyError, OverflowError, OSError, AttributeError):
        raise ValueError("invalid_review_packet") from None
