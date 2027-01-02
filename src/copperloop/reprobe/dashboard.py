"""A self-contained, offline view of the paired replacement-instrument study."""

from html import escape

_ARMS = {
    "keep": "保持原样",
    "timing": "仅改时序",
    "resistors": "仅改电阻",
    "fixed": "固定配置",
    "guarded": "固定检查",
    "joint": "联合搜索",
}
_LEAD = ("guarded", "joint")
_STATUS = {"pass": "通过", "failed": "未通过", "review": "转人工", "unresolved": "未决"}


def _summary(arm, totals, feasible, healthy, infeasible):
    row = totals[arm]
    stats = [
        ("最小修改", f"{row['optimal']:d} / {feasible}"),
        ("原稿保留", f"{row['healthy_kept']:d} / {healthy}"),
        ("无解转人工", f"{row['correct_review']:d} / {infeasible}"),
        ("更换电阻", f"{row['parts']:d} 件"),
        ("调整时序", f"{row['clocks']:d} 次"),
        ("计算量", f"{row['work']:,d}"),
    ]
    counters = "".join(f"<div><dt>{k}</dt><dd>{v}</dd></div>" for k, v in stats)
    return f"""<article class="{arm}">
<h3>{_ARMS[arm]}</h3><div class="score"><strong>{row["passed"]:d}</strong>
<span>/ {feasible}</span><span>有解起点通过数</span></div>
<progress aria-label="{_ARMS[arm]}有解起点通过数" max="{feasible}" value="{row["passed"]:d}"></progress>
<dl class="stats">{counters}</dl></article>"""


def _totals(totals):
    labels = {
        "passed": "通过",
        "optimal": "最小修改",
        "healthy_kept": "原稿保留",
        "failed": "未通过",
        "review": "转人工",
        "correct_review": "无解转人工",
        "unresolved": "未决",
        "parts": "换件",
        "clocks": "调时序",
        "work": "计算量",
    }
    head = "".join(f"<th>{label}</th>" for label in labels.values())
    rows = []
    for arm, name in _ARMS.items():
        cells = "".join(
            f'<td data-label="{label}">{totals[arm][key]:,d}</td>' for key, label in labels.items()
        )
        rows.append(f'<tr><th scope="row">{name}</th>{cells}</tr>')
    return f"""<details><summary>六种策略的完整统计</summary>
<table class="ledger"><thead><tr><th>策略</th>{head}</tr></thead>
<tbody>{"".join(rows)}</tbody></table>
<p>通过、未通过、转人工和未决分别计数。最小修改和原稿保留是通过项的子集，无解转人工是转人工的子集。</p></details>"""


def _tag(row):
    if row["status"] == "pass" and row["optimal"]:
        return '<span class="tag best">最小修改</span>'
    status = row["status"]
    return f'<span class="tag {status}">{_STATUS[status]}</span>'


def _decision(row, valid):
    if row["status"] == "review":
        return "网格内无解" if not valid else "仍有可行解"
    if row["status"] == "unresolved":
        return "待复核"
    if not row["parts"] and not row["clock_change"]:
        return "原样提交"
    parts = f"换 {row['parts']:d} 件" if row["parts"] else ""
    timing = "调时序" if row["clock_change"] else ""
    return " · ".join(x for x in (parts, timing) if x)


def _metric(value, limit, name):
    if value is None:
        return f'<div data-label="{name}" class="none">无读数</div>'
    failed = value > limit
    text = f"{value:.4%}"
    if failed and text == f"{limit:.4%}":
        text = f"&gt;{limit * 100:g}%"
    # The thin marker represents the limit, placed at 80% of the scale.
    width = max(0, min(100, 80 * value / limit))
    return f"""<div data-label="{name}" class="metric {"excess" if failed else ""}">
<b>{text}</b><span class="ratio"><i style="width:{width:.4f}%"></i></span>
{"<small>超限</small>" if failed else ""}</div>"""


def _part(order, row, field, label):
    active = order["active"]
    start = order["channels"][active][field]
    if row["channels"] is None:
        return f'<div data-label="{label}" class="none">—</div>'
    end = row["channels"][active][field]
    if start == end:
        return f'<div data-label="{label}">{end:d}</div>'
    refs = " · ".join(escape(e["ref"]) for e in row["edits"] if e["field"] == field)
    return f"""<div data-label="{label}" class="modified"><span>{start:d} → </span>
<b>{end:d}</b><small>{refs}</small></div>"""


def _clock(order, schedule):
    timing = [schedule[k] for k in ("wait_ns", "window_ns", "reads")]
    index = order["clocks"].index(timing)
    return f"T{index}", f"{timing[0] / 1000:g} / {timing[1] / 1000:g} / {timing[2]:d}"


def _time(order, row):
    schedule = row["schedule"]
    if schedule is None:
        return '<div data-label="等待 / 窗长 / 次数" class="none">—</div>'
    name, txt = _clock(order, schedule)
    parts = [("wait", schedule["wait_ns"])]
    if schedule["reads"] == 2:
        parts.extend([("discard", schedule["window_ns"]), ("gap", schedule["gap_ns"])])
    parts.append(("sample", schedule["window_ns"]))
    strip = "".join(f'<i class="{mode}" style="flex:{n:d}"></i>' for mode, n in parts)
    changed = ' class="changed"' if row["clock_change"] else ""
    return f"""<div data-label="等待 / 窗长 / 次数" class="clock">
<b{changed}>{name}</b> {txt}<span class="ticks" aria-hidden="true">{strip}</span></div>"""


def _arm(order, valid, arm, row):
    cost = "—" if row["work"] is None else f"{row['work']:,d}"
    return f"""<div class="run {arm}">
<div class="arm"><strong>{_ARMS[arm]}</strong><small>{_decision(row, valid)}</small></div>
<div class="status">{_tag(row)}</div>
{_part(order, row, "series_k", "串联 kΩ")}{_part(order, row, "shunt_k", "并联 kΩ")}
{_time(order, row)}
{_metric(row["max_error"], 0.05, "读数误差")}{_metric(row["max_kick"], 0.002, "原线偏差")}
<div data-label="计算量" class="cost">{cost}</div></div>"""


def _minimum(bounds):
    best = bounds["optimal"]
    if best is None:
        return "有限网格内无解，需转人工"
    count, clock = best
    if not count:
        return "只需调整时序" if clock else "原样可用"
    return f"最少换 {count:d} 件，" + ("还需调整时序" if clock else "可保留时序")


def _case(index, key, order, bounds, rows, selected):
    original = order["channels"][order["active"]]
    begin = order["initial"]
    name, clock = _clock(order, begin)
    elapsed = (
        begin["wait_ns"]
        + begin["window_ns"] * begin["reads"]
        + begin["gap_ns"] * (begin["reads"] - 1)
    )
    runs = "".join(_arm(order, bounds["valid"], arm, rows[arm]) for arm in _ARMS)
    title = escape(key)
    hidden = "" if index == selected else " hidden"
    return f"""<article class="case" id="case-{index}" aria-label="{title}"{hidden}>
<div class="context">
<div><small>原阻值 · 第 {order["active"] + 1:d} 路</small>
<b>串联 {original["series_k"]:d} · 并联 {original["shunt_k"]:d} kΩ</b></div>
<div><small>初始时序 · {begin["hold_pf"]:d} pF · 共 {elapsed / 1000:g} µs</small><b>{name}　{clock}</b></div>
<div><small>穷举复核 · {bounds["valid"]:,d} 个可行组合</small><b>{_minimum(bounds)}</b></div>
</div>
<div class="runs"><div class="run heading">
<div>策略与改动</div><div>结果</div><div>串联 kΩ</div><div>并联 kΩ</div>
<div>等待 / 窗长 / 次数</div><div>读数误差<small>上限 5%</small></div>
<div>原线偏差<small>上限 0.2%</small></div><div>计算量</div></div>
{runs}</div></article>"""


def _selector(index, key, order, rows, selected):
    initial = order["initial"]
    name, _ = _clock(order, initial)
    active = str(index == selected).lower()
    tags = "".join(_tag(rows[a]) for a in _LEAD)
    return f"""<button class="option" data-index="{index}" aria-pressed="{active}"
aria-controls="case-{index}" data-title="{escape(key)}">
<b>{initial["hold_pf"]:d} pF · {name}</b><span class="marks">{tags}</span></button>"""


def _workspace(data):
    orders = data["orders"]
    keys = sorted(orders)
    rows = data["rows"]
    bounds = data["bounds"]["tasks"]
    jobs = sorted({o["job"] for o in orders.values()})
    # Prefer an example where the two leading policies disagree on minimality.
    selected = next(
        (
            i
            for i, k in enumerate(keys)
            if rows[k]["joint"]["optimal"] != rows[k]["guarded"]["optimal"]
        ),
        0,
    )
    buttons, groups, cases = [], [], []
    for j, job in enumerate(jobs):
        active = orders[keys[selected]]["job"] == job
        buttons.append(
            f'<button class="job" data-job="{j}" aria-pressed="{str(active).lower()}"'
            f' aria-controls="job-{j}">{escape(job)}</button>'
        )
        options = []
        for i, key in enumerate(keys):
            if orders[key]["job"] != job:
                continue
            options.append(_selector(i, key, orders[key], rows[key], selected))
            cases.append(_case(i, key, orders[key], bounds[key], rows[key], selected))
        hidden = "" if active else " hidden"
        groups.append(
            f'<div class="options" id="job-{j}" data-job="{j}"{hidden}>{"".join(options)}</div>'
        )
    return f"""<section class="work">
<div class="tools"><h2>逐题对照</h2><div class="step">
<button id="prev" aria-label="上一题">←</button>
<output aria-live="polite">{selected + 1} / {len(keys)}　{escape(keys[selected])}</output>
<button id="next" aria-label="下一题">→</button></div></div>
<nav aria-label="选择工单">{"".join(buttons)}</nav>
<p class="guide">选择保持电容与初始时序。下方每组标签左侧为固定检查，右侧为联合搜索。</p>
{"".join(groups)}
<div class="legend"><span><i class="wait"></i>等待</span><span><i class="discard"></i>弃读</span>
<span><i class="gap"></i>间隔 2 µs</span><span><i class="sample"></i>末次采样</span>
<span>等待和窗长单位为 µs</span><span>读数误差 ≤ 5%　原线偏差 ≤ 0.2%</span></div>
{"".join(cases)}</section>"""


_TOP = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'unsafe-inline';base-uri 'none';form-action 'none'">
<title>CopperLoop · 采样仪变更与最小修改</title>
<style>
*{box-sizing:border-box}
:root{--ink:#152f3a;--muted:#536b76;--line:#d5dfe1;--accent:#08775e;--amber:#945000;--paper:#f4f7f7}
[hidden]{display:none!important}
body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.58 system-ui,"PingFang SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
main{width:min(94%,1150px);margin:0 auto;padding:20px 0 36px}
p,dl,dd,h1,h2,h3{margin:0}small{display:block;color:var(--muted);font-size:12px}
header,.brand,.tools,.step,.legend,nav,.marks,.score{display:flex;align-items:center}
header,.tools{justify-content:space-between;gap:12px}
header{border-bottom:1px solid var(--line);padding-bottom:14px;color:var(--muted);font-size:13px}
.brand{gap:10px;color:var(--ink);font-size:20px;font-weight:680;letter-spacing:-.65px}
.brand svg{color:var(--accent)}
h1{margin:26px 0 7px;font-size:clamp(26px,3vw,37px);line-height:1.32;letter-spacing:-1px;text-wrap:balance}
h2{font-size:21px;letter-spacing:-.5px}h3{font-size:16px}
.scope,.note,.guide,details p,footer{font-size:13px;color:var(--muted);text-wrap:pretty}
.scope{font-size:15px}
.scope b{color:var(--ink)}
.cards{display:grid;grid-template-columns:1fr 1fr;gap:15px;margin:20px 0 12px}
.cards article{border:1px solid var(--line);border-radius:14px;background:#fff;padding:18px 24px}
.cards .joint{background:#123c43;color:#fff;border-color:#123c43}
.score{gap:8px;font-size:17px;align-items:baseline;line-height:1.2;margin:7px 0 8px}
.score strong{font-size:39px;font-weight:610;letter-spacing:-1px}
.score span:last-child{font-size:13px;margin-left:3px}
progress{display:block;appearance:none;width:100%;height:6px;border:0;border-radius:5px;overflow:hidden;background:#e4eeee;--fill:#258471}
progress::-webkit-progress-bar{background:#e4eeee}progress::-moz-progress-bar{background:var(--fill)}
progress::-webkit-progress-value{background:var(--fill);border-radius:5px}
.joint progress{background:#33555c;--fill:#81e5c3}
.joint progress::-webkit-progress-bar{background:#33555c}
.stats{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px 12px;margin-top:15px}
dt{font-size:12px;color:var(--muted)}.joint dt,.joint .score span{color:#c1ddda}
dd{font-size:17px;font-weight:610}
details{margin-top:10px;font-size:13px}summary{cursor:pointer;color:#056652;font-weight:600}
.ledger{border-collapse:collapse;width:100%;text-align:right;background:white;font-size:13px;margin-top:10px}
.ledger td,.ledger th{padding:10px 7px;border-bottom:1px solid #e4ebed}
.ledger tr th:first-child{text-align:left}
thead,.heading{background:#e8eff0;color:#405c65}details p{margin-top:9px}
.work{margin-top:24px;background:#fff;border:1px solid var(--line);border-radius:14px;overflow:hidden}
.tools{padding:17px 21px 0}
button{background:white;color:var(--ink);font:inherit;font-size:14px;cursor:pointer;border-radius:8px;border:1px solid var(--line)}
button:focus-visible,summary:focus-visible{outline:3px solid #cf7730;outline-offset:2px}
button:hover{border-color:var(--accent)}
button:disabled{opacity:.42;cursor:default}
.step{gap:8px}
.step button{width:36px;height:34px;line-height:1;font-size:17px}
output{text-align:center;font:13px ui-monospace,monospace;min-width:176px}
nav{margin:12px 20px 0;gap:6px;flex-wrap:wrap}
.job{padding:6px 15px;font-size:13px;font-weight:610}
.job[aria-pressed=true]{color:white;background:var(--ink);border-color:var(--ink)}
.guide{margin:13px 21px 8px}
.options{margin:0 20px;display:grid;grid-template-columns:repeat(5,minmax(0,1fr));gap:8px}
.option{padding:9px 3px 10px}
.option b{font-size:14px}
.option[aria-pressed=true]{box-shadow:inset 0 0 0 1px var(--accent);border-color:var(--accent);background:#f1faf6;color:#085c4a}
.marks{justify-content:center;gap:5px;margin-top:6px}
.tag{display:inline-block;line-height:1.4;border-radius:5px;padding:4px 7px;font-size:12px;font-weight:600;white-space:nowrap}
.best{background:#d8f4e9;color:#005c43}.pass{background:#e0eef7;color:#155277}
.review{background:#fdeecf;color:#805214}.unresolved{background:#eaeaf1;color:#524f74}
.failed{background:#fce6df;color:#923916}
.marks .tag{padding:3px 6px;font-size:11.5px}
.legend{margin:16px 21px;gap:6px 15px;flex-wrap:wrap;font-size:12px;color:var(--muted)}
.legend span{display:flex;align-items:center;gap:6px}.legend span:last-child{margin-left:auto}
.legend i{width:15px;height:7px;border-radius:2px}
.wait{background:#bdccd3}.discard{background:#df9e49}.gap{background:#fff;border:1px solid #879eaa}.sample{background:var(--accent)}
.context{padding:14px 21px;background:#f5f9f9;border-block:1px solid #e1e9ea;display:grid;grid-template-columns:1fr 1fr 1.18fr;gap:12px}
.context b{display:block;font-weight:600;margin-top:3px;font-size:14px}
.context div:last-child b{color:#09614e}
.run{display:grid;grid-template-columns:1.22fr .88fr .96fr .96fr 1.55fr 1.12fr 1.12fr 1fr;align-items:center;gap:10px;padding:13px 21px;font-size:14px}
.run+.run{border-top:1px solid #e4ebed}
.run.guarded,.run.joint{background:#f2f9f7}
.run.heading{font-size:12px;font-weight:600;padding-block:10px}
.heading small{font-weight:400}
.arm strong{font-weight:620}.arm small{margin-top:3px}
.modified span{font-size:12px;color:var(--muted)}.modified b,.changed{color:var(--accent)}
.modified small{overflow-wrap:anywhere}
.cost,.heading div:last-child{text-align:right}
.clock,.cost,.metric,.modified,.none{font-size:13px}
.clock b{font-size:12px;margin-right:3px}
.ticks,.ratio{display:flex;width:min(100%,132px);height:5px;overflow:hidden;border-radius:2px;margin-top:6px}
.ratio{position:relative;background:#e1eae9;width:min(100%,99px)}
.ratio:after{content:"";position:absolute;left:80%;background:#233a42;inset-block:0;width:1px}
.ratio i{background:#51a58d}
.metric b{font-weight:550}
.excess,.excess small{color:#a13f18}.excess .ratio i{background:#d57445}
.none{color:#73818b}
footer{border-top:1px solid var(--line);padding-top:17px;margin-top:22px;display:grid;grid-template-columns:1fr 1fr;gap:16px 34px}
footer b{display:block;color:var(--ink);margin-bottom:3px}
@media(max-width:980px){
.run{padding-inline:13px;gap:6px;font-size:13px}
.marks .tag{font-size:11px;padding:3px}.marks{gap:3px}
.legend span:last-child{margin-left:0}
.ledger td,.ledger th{padding:7px 4px;font-size:12px}
.stats{grid-template-columns:repeat(3,minmax(0,1fr));gap:9px}
.cards article{padding:17px}
dd{font-size:15px}
.context b{font-size:13px}
}
@media(max-width:875px){
.runs{display:grid;grid-template-columns:1fr 1fr;gap:10px;padding:12px}
.run.heading{display:none}
.run{grid-template-columns:1fr 1fr;gap:12px;padding:13px;border:1px solid #e4ebed;border-radius:9px;align-items:start}
.status{justify-self:end}.arm strong{font-size:15px}
.run [data-label]:before,.ledger td:before{display:block;content:attr(data-label);color:var(--muted);font-size:11px;margin-bottom:2px;font-weight:400}
.run .cost{text-align:left;grid-row:3;grid-column:2}
.clock{white-space:nowrap}.run .metric{grid-row:4}
.ledger,.ledger tbody,.ledger tr,.ledger th,.ledger td{display:block;text-align:left}
.ledger tbody{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:10px;background:var(--paper)}
.ledger thead{display:none}
.ledger tbody tr{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;background:white;padding:11px;border:1px solid var(--line);border-radius:9px}
.ledger td,.ledger th{font-size:13px;padding:0;border:0}.ledger th{grid-column:1/-1}
.ledger td:last-child{grid-column:span 2}
.options{gap:6px;margin:0 12px}.tools{padding-inline:13px}
nav,.guide,.legend{margin-inline:13px}
.context{padding-inline:13px}
}
@media(max-width:730px){
main{width:94%;padding-top:13px}
h1{margin:18px 0 6px}.brand{font-size:18px;gap:6px}
.scope{font-size:13px}
header{padding-bottom:11px;font-size:12px}
.cards{gap:8px;margin-top:15px}
.cards article{padding:13px;border-radius:11px}
.stats{grid-template-columns:1fr 1fr;gap:7px 5px}
.stats>div:last-child{grid-column:1/-1}
.score{gap:4px;flex-wrap:wrap;font-size:14px}
.score strong{font-size:30px}.score span:last-child{font-size:12px;margin:0 0 0 2px}
dd{font-size:14px}dt{font-size:11px}
.options{grid-template-columns:repeat(3,minmax(0,1fr))}
.context{grid-template-columns:1fr 1fr;gap:9px}.context div:last-child{grid-column:1/-1}
.context b{font-size:13px}
footer{grid-template-columns:1fr}
}
@media(max-width:620px){
.runs,.ledger tbody{grid-template-columns:1fr}
.ledger tbody tr{grid-template-columns:repeat(4,minmax(0,1fr))}
.run{grid-template-columns:1fr 1fr;gap:10px 20px;padding:15px}
.run .ratio,.ticks{width:100%;max-width:none}
.arm small{display:block}
.tools{flex-wrap:wrap;gap:6px}
.tools h2{font-size:18px}
.step{gap:5px}output{min-width:145px;font-size:12px}
.step button{width:33px;height:34px}
nav{display:grid;grid-template-columns:1fr 1fr}
.job{padding:8px 5px}
.score span:last-child{width:100%}
.cards article{padding:12px}
.stats{grid-template-columns:1fr}
.stats>div{display:flex;justify-content:space-between;align-items:baseline;gap:5px;flex-wrap:wrap}
.stats>div:last-child{display:block}.stats>div:last-child dd{margin-top:1px}
.legend{gap:6px 10px}
.marks{gap:2px}
.marks .tag{font-size:10px;padding:2px 3px}
.option b{font-size:13px}
}
@media(max-width:390px){
.options{grid-template-columns:1fr 1fr}
.step{width:100%;justify-content:space-between}.cards article{padding:10px}
header{font-size:11px}.brand svg{width:22px}
.context{grid-template-columns:1fr}
.ledger tbody tr{grid-template-columns:repeat(3,minmax(0,1fr))}
}
@media print{body{background:white}main{width:100%}nav,.options,.guide,.step button{display:none}.cards .joint{background:white;color:var(--ink)}.joint dt,.joint .score span{color:var(--muted)}.run{break-inside:avoid}}
</style></head><body><main>
<header><div class="brand">
<svg width="28" height="25" viewBox="0 0 28 25" fill="none" stroke="currentColor" stroke-width="2.4" aria-hidden="true">
<path d="M5 7v10l4 4h9l5-5V7l-3-3H10M10 9h7v7h-7z" stroke-linejoin="round"/>
<circle cx="5" cy="5" r="2.7"/></svg>CopperLoop</div>
<span>工程复核　/　v1.8.2</span></header>
<h1>更换采样仪后，最少需要换几颗电阻？</h1>"""


_END = """<footer>
<div><b>比较范围</b>
固定检查只组合原阻值、预设阻值与两种对应时序，最多检查四种搭配。
联合搜索在允许的阻值和四种时序中选取方案。最小修改先减少换件数，再优先保留原时序。</div>
<div><b>读数与偏差</b>
两项都显示跨工况最大值。读数误差比较末次读数和新稳态探针电压，原线偏差比较各读窗末的线路电压和新稳态值，含弃读。各自除以对应摆幅。短线标出限值。</div>
<div><b>工单边界</b>
同一块板上的不同工单分别构建。只允许改动指定通道的两个电阻与仪器时序。保留原位置、走线与其余通道。
每次提交计算上限为 10,000,000 单位。</div>
<div><b>复核边界</b>
只统计两批配对后的开发记录。合成仪器模型与有限网格结论仅适用于本次开发工况，无法推断模型能力、盲测表现或实物可靠性。</div>
</footer></main>
<script>
"use strict";
const all = selector => Array.from(document.querySelectorAll(selector));
const jobs = all(".job"), groups = all(".options"), options = all(".option"), cases = all(".case");
const prev = document.getElementById("prev"), next = document.getElementById("next");
let selected = options.findIndex(b => b.getAttribute("aria-pressed") === "true");
function show(n) {
  if (n < 0 || n >= options.length) return;
  selected = n;
  const item = options[n], group = item.parentElement;
  groups.forEach(g => g.hidden = g !== group);
  jobs.forEach(b => b.setAttribute("aria-pressed", b.dataset.job === group.dataset.job));
  options.forEach(b => b.setAttribute("aria-pressed", b === item));
  cases.forEach(c => c.hidden = c.id !== item.getAttribute("aria-controls"));
  document.querySelector("output").textContent = (n + 1) + " / " + options.length + "　" + item.dataset.title;
  prev.disabled = n === 0;
  next.disabled = n + 1 === options.length;
}
jobs.forEach((button,i) => button.addEventListener("click", () => {
  const group = groups[i];
  if (group.hidden) show(options.indexOf(group.querySelector(".option")));
}));
options.forEach((button,i) => button.addEventListener("click", () => show(i)));
prev.addEventListener("click", () => show(selected - 1));
next.addEventListener("click", () => show(selected + 1));
show(selected);
</script></body></html>"""


def render(data) -> str:
    """Render an already validated paired result. No raw project files are needed."""
    orders = data["orders"]
    bounds = data["bounds"]["tasks"]
    totals = data["totals"]["arms"]
    families = len({o["kind"] for o in orders.values()})
    jobs = {o["job"] for o in orders.values()}
    boards = len({job.split("-")[0] for job in jobs})
    feasible = sum(t["optimal"] is not None for t in bounds.values())
    healthy = sum(t["action"] == "keep" for t in bounds.values())
    infeasible = len(orders) - feasible
    scope = f"""<p class="scope">{families} 个电路族，{boards} 块开发板，{len(jobs)} 份独立工单。
{len(orders)} 个起点中，<b>{feasible} 个有解</b>，其中 {healthy} 个原样可用。
其余 {infeasible} 个在有限网格内无解。</p>"""
    top = "".join(_summary(a, totals, feasible, healthy, infeasible) for a in _LEAD)
    summary = f"""<section aria-label="重点策略对照" class="cards">{top}</section>
<p class="note">最小修改表示通过验收且改动最少。换件和调整时序只累计通过项，计算量包含所有起点的检查与动态计算。</p>"""
    return "".join((_TOP, scope, summary, _totals(totals), _workspace(data), _END))
