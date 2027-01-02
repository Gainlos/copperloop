"""Offline review of extension deliveries. Only a narrow projection of each receipt is used."""

import base64
import hashlib
import json
import math
import re
from pathlib import Path

from . import schema

# stable order for the comparison and the three drill-down panels
METRICS = {
    "ctrl_gain": ("直流增益", ""),
    "ctrl_t95_ms": ("建立时间 t95", "ms"),
    "ctrl_ripple_mv_pp": ("峰峰纹波", "mVpp"),
    "mon_gain": ("直流增益", ""),
    "mon_t95_ms": ("建立时间 t95", "ms"),
    "mon_ripple_mv_pp": ("峰峰纹波", "mVpp"),
    "mon_step_max_v": ("阶跃最高电压", "V"),
    "mon_step_min_v": ("阶跃最低电压", "V"),
    "fault_current_ma": ("短路电流", "mA"),
    "fault_ctrl_gain": ("短路时 CTRL 增益", ""),
}


def _num(value):
    return value if type(value) in (int, float) and math.isfinite(value) else None


def _code(value):
    return value if isinstance(value, str) and re.fullmatch("[a-zA-Z0-9_.-]{1,80}", value) else ""


def _design(design):
    if not design:
        return None
    # Never serialize raw CAD, arbitrary participant keys or user-supplied SVG.
    parts, tracks = [], []
    for part in design["parts"]:
        ref = part["ref"]
        if not (
            re.fullmatch(r"[RC]10[1-5]|TP101", ref)
            and re.fullmatch(r"[A-Za-z0-9.]{1,16}", part["value"])
            and schema.in_bounds(part["x"], part["y"])
            and part["angle"] in (0, 90, 180, 270)
            and len(part["nets"]) == (1 if ref == "TP101" else 2)
            and all(n in schema.NODES for n in part["nets"])
        ):
            raise ValueError("invalid review component")
        parts.append({k: part[k] for k in ("ref", "value", "nets", "x", "y", "angle")})
    length = 0
    for route in design["tracks"]:
        pts = route["points"]
        if not (
            route["net"] in schema.NODES
            and route["layer"] in ("F.Cu", "B.Cu")
            and _num(route["width"])
            and 0 < route["width"] <= 1
            and len(pts) >= 2
            and all(len(pt) == 2 and schema.in_bounds(*pt) for pt in pts)
        ):
            raise ValueError("invalid review track")
        length += sum(math.dist(a, b) for a, b in zip(pts[:-1], pts[1:], strict=True))
        tracks.append({k: route[k] for k in ("net", "layer", "width", "points")})
    if not parts:
        return None
    return dict(parts=parts, tracks=tracks, length=round(length, 3))


def _metric(key, limit, measurements):
    """Distance to the nearest bound in the original unit, signed for violations."""
    lo, hi = limit
    if lo is None and hi is None:
        raise ValueError("unbounded metric")
    span = hi - lo if None not in (lo, hi) else abs(lo if hi is None else hi)
    if span <= 0:
        raise ValueError("invalid review bounds")
    points = []
    for i, case in enumerate(measurements):
        value = _num(case["metrics"].get(key))
        gate = case["gates"].get(key)
        margin = None
        if value is not None and type(gate) is bool:
            margin = min(
                (value - lo) if lo is not None else math.inf,
                (hi - value) if hi is not None else math.inf,
            )
        points.append(
            dict(
                index=i,
                value=value,
                margin=margin,
                ratio=margin / span if margin is not None else None,
            )
        )
    observed = [p for p in points if p["margin"] is not None]
    worst = min(observed, key=lambda p: p["ratio"]) if observed else None
    label, unit = METRICS[key]
    return dict(
        key=key,
        label=label,
        unit=unit,
        bounds=limit,
        points=points,
        worst=worst,
        missing=len(observed) != len(measurements),
    )


def _pack(row):
    role = row["role"]
    if (
        role not in ("witness", "negative", "solver")
        or not _code(row["name"])
        or not isinstance(row["label"], str)
    ):
        raise ValueError("invalid review identity")
    record = row["record"]
    physical = record.get("physical", {})
    after = physical.get("after", {})
    checks = physical.get("checks", {})
    er = record.get("electrical", {})
    measurements = er.get("measurements", [])
    cases = [
        {k: _num(m.get(k)) for k in ("corner", "source_ohm", "load_ohm", "r_factor", "c_factor")}
        for m in measurements
    ]
    metrics = [
        _metric(k, er["limits"][k], measurements)
        for k in METRICS
        if measurements and k in er.get("limits", {})
    ]
    problems = [_code(k) for k in checks if checks[k] is False]
    issue = _code(record.get("issue")) or next(
        (_code(v) for v in er.get("errors", {}).values()), ""
    )
    return dict(
        name=row["name"],
        label=row["label"],
        role=role,
        design=_design(row.get("design")),
        status=_code(record.get("status")) or "unresolved",
        issue=issue,
        types={_code(k): _num(v) for k, v in after.get("types", {}).items() if _code(k)},
        violations={
            k: {
                category: _num(v.get(category))
                for category in ("error", "warning", "excluded_error", "other", "excluded_other")
            }
            for k, v in after.get("violations", {}).items()
            if k in ("erc", "drc", "opens", "parity")
        },
        checks=problems,
        metrics=metrics,
        cases=cases,
        ngspice=_code(er.get("ngspice")),
        submitted=_code(record.get("receipt", {}).get("submitted")),
        saved=_code(after.get("saved")),
        observations=_code(er.get("observations_sha256")),
    )


def render(rows: list[dict], out: Path):
    """Create a new, self-contained report. Refuse to overwrite previous evidence."""
    packed = [_pack(row) for row in rows]
    if not packed or len(set(row["name"] for row in packed)) != len(packed):
        raise ValueError("expected one or more distinct review records")
    data = json.dumps(packed, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    data = data.replace("&", r"\u0026").replace("<", r"\u003c").replace(">", r"\u003e")
    integrity = base64.b64encode(hashlib.sha256(_JS.encode()).digest()).decode("ascii")
    page = (
        _HEAD.replace("@HASH@", integrity)
        + _CSS
        + _BODY
        + data
        + "</script><script>"
        + _JS
        + "</script></body></html>"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("xb") as stream:
        stream.write(page.encode("utf-8"))


_HEAD = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-@HASH@'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CopperLoop · PWM 监测端口工程审查</title>
<style>"""

_CSS = """
*{box-sizing:border-box}
:root{--ink:#142e33;--muted:#566d70;--line:#d9e2de;--paper:#fff;--pine:#036957;--soft:#e6f4ef;--bad:#ab422e;--mono:ui-monospace,SFMono-Regular,Consolas,monospace}
body{margin:0;color:var(--ink);background:#f2f5f2;font:14px/1.6 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;-webkit-font-smoothing:antialiased}
h1,h2,h3,p,figure{margin:0}
button,select{font:inherit;color:inherit;border:0;border-radius:7px;background:none;cursor:pointer}
button:focus-visible,summary:focus-visible,select:focus-visible,[role=button]:focus-visible{outline:3px solid #d58f2f;outline-offset:3px}
[hidden]{display:none!important}
button{transition:background-color .14s ease}
button:hover{background:#edf3f0}
.flex{display:flex;align-items:center;gap:12px}
.between{justify-content:space-between}
.wrap{width:min(1340px,94%);margin:auto}
header{background:white;border-bottom:1px solid var(--line)}
header .wrap{height:66px}
.brand{font-size:21px;font-weight:720;letter-spacing:-.8px;gap:9px}
.brand svg{width:34px;height:34px}
.navtitle{font-size:14px;border-left:1px solid var(--line);padding-left:17px;margin-left:7px;font-weight:500;color:var(--muted);letter-spacing:.04em}
.mono,code,td,.count{font-family:var(--mono);font-variant-numeric:tabular-nums}
.muted,small{color:var(--muted)}
small,.small{font-size:12px}
.mark{display:inline-flex;align-items:center;gap:7px;color:var(--muted);font-size:12px}
.mark:before,.dot{content:"";display:inline-block;width:7px;height:7px;border-radius:50%;background:currentColor;flex:none}
.mark:before{color:var(--pine)}
.intro{margin:27px 0 23px;align-items:flex-end}
h1{font-size:clamp(25px,2.6vw,35px);line-height:1.27;font-weight:680;letter-spacing:-.04em}
.intro p{color:var(--muted);font-size:14px;margin-top:6px}
.compare{font-weight:550;white-space:nowrap;gap:8px;background:#11483f;color:white;padding:10px 17px;margin-bottom:2px}
.compare:hover{background:var(--pine)}
.grid{display:grid;grid-template-columns:248px minmax(0,1fr);gap:20px;align-items:start}
.panel{background:var(--paper);border:1px solid var(--line);border-radius:15px;box-shadow:0 2px 5px #18393005}
aside{padding:18px 10px;min-width:0}
aside h2{padding:0 9px 3px;font-size:16px}
.count{font-size:12px;background:#edf2ef;border-radius:6px;color:#496364;padding:2px 7px}
aside h3{color:var(--muted);font-size:12px;letter-spacing:.08em;padding:16px 9px 6px;font-weight:550}
.item{display:flex;width:100%;gap:11px;align-items:center;text-align:left;padding:11px 10px;overflow-wrap:anywhere}
.item+.item{margin-top:3px}
.item strong{display:block;font-size:14px;font-weight:560;line-height:1.4}
.item small{display:block;margin-top:3px;line-height:1.45}
.item[aria-current=true]{background:var(--soft);box-shadow:inset 3px 0 0 var(--pine)}
.item[aria-current=true] strong{color:#035748}
.item[aria-current=true] small{color:#387268}
.ok{--tone:#096e56;--bg:#e3f6ed}
.bad{--tone:var(--bad);--bg:#fff0e9}
.other{--tone:#6c6349;--bg:#f5f1e5}
.dot{color:var(--tone)}
#picker{display:none}
main{min-width:0}
.panel+.panel{margin-top:16px}
.inspect{overflow:hidden}
.pad{padding:19px 23px}
.kicker{font:11px/1.5 var(--mono);color:var(--muted);letter-spacing:.08em;overflow-wrap:anywhere}
h2{font-size:21px;font-weight:650;line-height:1.4;letter-spacing:-.01em;overflow-wrap:anywhere}
h3{font-size:16px;font-weight:640}
.tag{background:var(--bg);color:var(--tone);font-weight:600;font-size:12px;display:inline-flex;gap:7px;align-items:center;border-radius:6px;padding:5px 10px;white-space:nowrap}
.callout{margin:0 21px 17px;background:var(--bg);color:var(--tone);border-radius:8px;padding:11px 14px;font-size:13px;overflow-wrap:anywhere}
.board{position:relative;background:#102b32;color:#edf7f1;background-image:radial-gradient(#49616877 .8px,transparent .9px);background-size:16px 16px;overflow:hidden}
.boardhead{padding:14px 21px 4px;color:#cce0df;font-size:12px;gap:8px;flex-wrap:wrap}
#legend{flex-wrap:wrap;gap:13px}
.key{display:flex;align-items:center;gap:6px;font:11px var(--mono);color:#d9e9e6}
.key i{display:block;width:14px;height:3px;border-radius:2px}
.map{display:block;width:100%;height:clamp(205px,19vw,265px)}
.map text{font-family:var(--mono);pointer-events:none}
.map [role=button]{cursor:pointer}
.map [role=button]:hover .outline,.map [role=button]:focus-visible .outline{stroke:#fff;stroke-width:2.5}
.boardfoot{padding:2px 21px 13px;font-size:11px;color:#b6cecc;flex-wrap:wrap;gap:7px}
.readout{padding:14px 21px;flex-wrap:wrap;gap:10px}
#parts{flex-wrap:wrap;gap:6px}
#parts button{padding:4px 10px;font:12px/1.5 var(--mono);border:1px solid var(--line)}
#parts button[aria-pressed=true]{border-color:#418977;background:var(--soft);color:#065f4f}
#probe{font-size:12px;color:var(--muted);overflow-wrap:anywhere}
#evidence{border-top:1px solid #e5eae7}
#evidence summary{padding:11px 21px;cursor:pointer;color:#425c60;font-size:12px}
#evidence[open] summary{font-weight:600;background:#f8faf9}
#details{padding:8px 21px 16px;font-size:12px;overflow-wrap:anywhere}
#details p{margin-top:4px}
#details code{font-size:11px}
#electric{padding:20px 22px}
#domains{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:10px;margin:15px 0}
.domain{padding:13px 15px;text-align:left;border:1px solid var(--line);border-radius:10px}
.domain[aria-pressed=true]{box-shadow:inset 0 0 0 1px var(--tone);border-color:var(--tone);background:var(--bg)}
.domain span:first-child{font-size:13px;font-weight:570}
.domain .delta{font:600 clamp(18px,1.5vw,23px)/1.4 var(--mono);letter-spacing:-.05em;color:var(--tone);margin:4px 0}
.domain small{display:block}
.cases{display:flex;gap:5px;align-items:center;flex-wrap:wrap;margin-top:19px}
.cases button{font:12px/1.5 var(--mono);padding:6px 9px;min-width:35px;color:var(--tone);background:var(--bg)}
.cases button[aria-pressed=true]{color:white;background:#1e4246}
.cases button:first-child{font-family:inherit;padding:6px 13px}
#casehint{font-size:12px;color:var(--muted);margin:10px 0}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{white-space:nowrap;text-align:right;border-bottom:1px solid #e4ebe7;padding:10px 6px}
th{color:var(--muted);font-size:12px;font-weight:500;background:#f5f8f6}
th:first-child,td:first-child{text-align:left;font-family:inherit;padding-left:12px}
th:last-child,td:last-child{padding-right:12px}
td.delta{color:var(--tone);font-weight:600}
td button{color:var(--pine);border:1px solid #e0e8e4;padding:1px 7px}
.note{font-size:12px;color:var(--muted);margin-top:12px}
footer{margin:25px auto 40px;font-size:12px;color:var(--muted)}
dialog{width:min(850px,94vw);max-height:90dvh;overflow:auto;border:1px solid var(--line);border-radius:16px;color:var(--ink);padding:22px 24px;box-shadow:0 24px 90px #001f2530}
dialog::backdrop{background:#0c2129a3}
.close{font-size:25px;line-height:34px;width:34px}
#twins{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:12px;margin:15px 0}
#twins .board{border-radius:10px;padding:10px 14px}
#twins .map{height:160px}
#twins p{font-size:12px;color:#c8dfdb}
#twins h3{overflow-wrap:anywhere}
#comparison th{white-space:normal;overflow-wrap:anywhere}
@media(max-width:960px){
.grid{grid-template-columns:205px minmax(0,1fr);gap:12px}
.pad,#electric{padding:16px}
.domain{padding:10px}
.domain small{font-size:11px}
}
@media(max-width:820px){
.wrap{width:94%}
.grid{display:block}
aside{display:none}
#picker{display:block;width:100%;border:1px solid var(--line);background:white;padding:12px;font-size:16px;margin-bottom:12px}
.intro{margin:20px 0 16px;align-items:center}
.intro p{font-size:12px}
.map{height:225px}
}
@media(max-width:570px){
header .wrap{height:54px}
.brand{font-size:18px}
.brand svg{width:29px;height:29px}
.navtitle{display:none}
.mark{font-size:11px}
.intro{display:grid;grid-template-columns:1fr auto;gap:6px 9px}
.intro>div{display:contents}
.intro p{grid-area:2/1/3/-1;margin:0}
.compare{font-size:12px;padding:8px 10px}
.compare svg{display:none}
.pad,#electric{padding:14px 12px}
h2{font-size:18px}
h3{font-size:15px}
.tag{padding:4px 7px}
.callout{margin:0 12px 12px}
.boardhead,.boardfoot,.readout{padding-left:13px;padding-right:13px}
.boardhead{align-items:flex-start}
.map{height:205px}
#legend{gap:8px}
.key{font-size:10px}
.key i{width:9px}
#evidence summary,#details{padding-left:13px;padding-right:13px}
#domains{gap:5px}
.domain{padding:9px 6px}
.domain span:first-child{font-size:12px}
.domain .delta{font-size:15px;overflow-wrap:anywhere}
.domain small{line-height:1.5;font-size:11px}
.cases{gap:4px}
.cases button{min-width:25px;padding:7px 6px}
.cases button:first-child{padding:7px 10px}
#metrics thead{display:none}
#metrics tr{display:grid;grid-template-columns:1fr 1fr auto;align-items:center;padding:11px 0;border-top:1px solid var(--line)}
#metrics td{padding:1px 3px;border:0;font-size:12px}
#metrics td:first-child{font-weight:600;grid-column:1/3}
#metrics td:nth-child(2){grid-column:1/3;grid-row:2;text-align:left;color:var(--muted)}
#metrics td:nth-child(3){grid-column:1;grid-row:3;text-align:left}
#metrics td:nth-child(4){grid-column:2/4;grid-row:3}
#metrics td:nth-child(5){grid-column:3;grid-row:1;text-align:right}
#metrics td:nth-child(2):before{content:"限值 "}
#metrics td:nth-child(3):before{content:"观测 "}
#metrics td:nth-child(4):before{content:"裕量 "}
dialog{padding:14px}
#twins{grid-template-columns:1fr;gap:6px}
#twins .map{height:106px}
#comparison{font-size:11px}
#comparison th,#comparison td{padding:6px 3px;white-space:normal;overflow-wrap:anywhere}
}
@media print{header,aside,#compare,#picker,.close{display:none}.grid{display:block}body{background:white}main,.panel{break-inside:avoid}.board{print-color-adjust:exact}}
"""
_BODY = """
</style></head><body>
<header><div class="wrap flex between">
 <div class="brand flex">
 <svg viewBox="0 0 36 36" fill="none" aria-hidden="true">
 <rect width="36" height="36" rx="10" fill="#085b50"/>
 <path d="M25 10H13L8 15v7l5 5h12M25 18H15" stroke="#f2faf1" stroke-width="2.3" stroke-linejoin="round"/>
 <g fill="#ffc373"><circle cx="25" cy="10" r="2.7"/><circle cx="25" cy="27" r="2.7"/><circle cx="15" cy="18" r="2.7"/></g></svg>
 CopperLoop<span class="navtitle">PCB 工程审查</span></div>
 <span class="mark">SNS07 · 离线报告</span>
</div></header>
<div class="wrap">
 <div class="intro flex between"><div>
 <h1>PWM 监测端口</h1>
 <p>从 LED_PWM 引出滤波测试点，核对原控制信号、监测输出与短路工况。</p></div>
 <button class="compare flex" id="compare" aria-haspopup="dialog" hidden>
 <svg viewBox="0 0 24 24" width="18" height="18" fill="none" stroke="currentColor" stroke-width="1.8" aria-hidden="true">
 <rect x="2" y="4" width="8" height="16" rx="2"/><rect x="14" y="4" width="8" height="16" rx="2"/></svg>对比两种拓扑</button>
 </div>
 <div class="grid">
 <aside class="panel"><h2 class="flex between">交付清单<span id="count" class="count"></span></h2>
 <nav id="list" aria-label="按角色选择交付"></nav></aside>
 <select id="picker" aria-label="切换交付方案"></select>
 <main>
 <section class="panel inspect">
  <div class="pad flex between"><div><div class="kicker" id="kicker"></div><h2 id="title" aria-live="polite"></h2></div>
    <span class="tag" id="status"></span></div>
  <div id="problem" class="callout" hidden></div>
  <figure id="figure"><div class="board">
   <div class="boardhead flex between"><span>局部布线</span><div class="flex" id="legend"></div></div>
   <svg class="map" id="map" role="group" aria-label="新增器件与铜线，选择器件查看连接"></svg>
   <figcaption class="boardfoot flex between"><span id="length"></span><span>仅示新增对象 · 焊盘外形为示意</span></figcaption>
  </div>
  <div class="readout flex between"><div class="flex" id="parts"></div><span id="probe" aria-live="polite"></span></div>
  </figure>
  <details id="evidence"><summary id="checks"></summary><div id="details"></div></details>
 </section>
 <section class="panel" id="electric" hidden>
   <div class="flex between"><h3>电气核验</h3><span class="muted small" id="ncase"></span></div>
   <div id="domains"></div>
   <div class="cases" id="cases" role="group" aria-label="选择观测工况"></div>
   <p id="casehint" aria-live="polite"></p>
   <table id="metrics" aria-label="电气限值与观测裕量"><thead><tr><th>检查项</th><th>限值</th><th>观测值</th><th>裕量</th><th>工况</th></tr></thead><tbody id="measure"></tbody></table>
   <p class="note">裕量是观测值到最近边界的距离，负值表示越界。组内按裕量占限值区间的比例选最差项，单侧限值以其绝对值为基准。未决项不补零。</p>
 </section>
 </main>
 </div>
 <footer>开发工程 SNS07 · 按交付记录展示 KiCad 检查与无源电路模拟。测试点负载及 0–3.3 V、20 kHz PWM 均为夹具设定。未验证完整产品、实物性能或器件供应。</footer>
</div>
<dialog id="dialog" aria-labelledby="dialog-title">
 <div class="flex between"><h2 id="dialog-title">拓扑对比</h2><button class="close" id="close" aria-label="关闭对比">×</button></div>
 <div id="twins"></div><table id="comparison" aria-label="两种交付的最差观测值"></table>
 <p class="note">每项分别取最接近限值或越界最远的观测值。两种开发方案的结果只适用于当前工单。</p>
</dialog>
<script type="application/json" id="data">"""

_JS = r"""
'use strict';
const $ = id => document.getElementById(id);
const rows = JSON.parse($('data').textContent);
const roles = {witness:'可行方案', solver:'求解结果', negative:'失败对照'};
const states = {pass:'通过',physical_failure:'物理检查失败',electrical_failure:'电气检查失败',
  unresolved:'未评分',invalid_delivery:'交付不合规',physical_only:'仅物理检查'};
const reasons = {bom_disagreement:'物料清单与设计不一致',unaccounted_change:'交付包含未声明的变更',
  original_mutation:'原有对象发生变更',timeout:'执行超时',worker:'执行环境异常',ngspice_missing:'仿真引擎不可用',
  shorting_items:'铜线短接',solder_mask_bridge:'阻焊桥接',unconnected_items:'未连接',clearance:'间距不足',
  native:'原生规则检查',order:'物料对应',scope:'变更范围',components:'器件一致性',linked:'图板关联',
  count:'数量核对',original:'原功能保留',wiring:'布线核对'};
const groups = {ctrl:'原功能 CTRL',mon:'新端口 MON',fault:'输出短路'};
const colors = {'/LED_PWM':'#ffc071','/MON':'#59ddbd','GND':'#93b6ce','/T1':'#c8afff','/T2':'#ff9995','/T3':'#f1e699','/T4':'#94e0fa'};
const color = name => colors[name] || '#fff';
const tone = s => s==='pass'?'ok':['physical_failure','electrical_failure','invalid_delivery'].includes(s)?'bad':'other';
const reason = k => Object.hasOwn(reasons,k)?reasons[k]:k;
const statusLabel = r => Object.hasOwn(states,r.status)?states[r.status]:states.unresolved;
const uniq = a => [...new Set(a)];
const two = x => String(x).padStart(2,'0');
const unit = p => p.ref.startsWith('R')?p.value+'Ω':p.ref.startsWith('C')?p.value+'F':p.value;
const summary = d => d.parts.filter(p=>p.ref!=='TP101').map(unit).join(' · ');
const number = v => {
  if (v==null) return '—';
  if (v===0) return '0';
  if (Math.abs(v)<.0001) return v.toExponential(2);
  return String(+v.toFixed(Math.abs(v)<1?5:3));
};
const signed = v => v==null?'—':(v>0?'+':'')+number(v);
const suffix = m => m.unit?' '+m.unit:'';
const limits = m => {
  const [a,b]=m.bounds;
  return (a===null?'≤ '+number(b):b===null?'≥ '+number(a):number(a)+' – '+number(b))+suffix(m);
};
function el(tag,parent,text,cls) {
  const node=document.createElement(tag);
  if (text!=null) node.textContent=text;
  if (cls) node.className=cls;
  parent.append(node);
  return node;
}
function button(parent,text,handler,cls) {
  const b=el('button',parent,text,cls);
  b.type='button'; b.addEventListener('click',handler);
  return b;
}
function svg(tag,parent,attrs,text) {
  const node=document.createElementNS('http://www.w3.org/2000/svg',tag);
  for (const [k,v] of Object.entries(attrs)) node.setAttribute(k,String(v));
  if (text!=null) node.textContent=text;
  parent.append(node);
  return node;
}
function worstMetric(metrics) {
  return metrics.filter(m=>m.worst).sort((a,b)=>a.worst.ratio-b.worst.ratio)[0];
}
const groupMetrics = (r,group)=>r.metrics.filter(m=>m.key.startsWith(group+'_'));
function problem(r) {
  const failed=r.metrics.filter(m=>m.worst?.margin<0).map(m=>{
    const label=groups[m.key.split('_')[0]];
    return label+' · '+m.label+'超限 '+number(-m.worst.margin)+suffix(m)+'（工况 '+two(m.worst.index+1)+'）';
  });
  const issues=Object.entries(r.types).map(([k,v])=>reason(k)+' × '+v);
  if (r.status==='physical_failure') return '物理门槛未通过，未进入仿真。'+(issues.join('、')||r.checks.map(reason).join('、'));
  if (r.status==='electrical_failure') return failed.join('  /  ')||'电气约束未通过。';
  if (r.status==='invalid_delivery') return '交付校验未通过。'+reason(r.issue);
  if (r.status!=='pass') return (r.status==='physical_only'?'仅完成物理检查。':'缺少完整评分。')+reason(r.issue);
  return '';
}

let current=0,selected=0,domain='mon',corner=-1;
const buttons=[];
const compareRows=rows.filter(r=>r.role==='witness' && r.design).slice(0,2);
function navigation(){
  $('count').textContent=rows.length;
  for(const [role,title] of Object.entries(roles)){
    const entries=rows.map((r,i)=>({r,i})).filter(x=>x.r.role===role);
    if(!entries.length)continue;
    el('h3',$('list'),title);
    const group=el('optgroup',$('picker'));group.label=title;
    for(const {r,i} of entries){
      const b=button($('list'),null,()=>show(i),'item '+tone(r.status));
      buttons[i]=b;
      el('span',b,null,'dot');
      const t=el('div',b);
      el('strong',t,r.label);
      el('small',t,r.status==='pass'&&r.design?summary(r.design):statusLabel(r));
      b.setAttribute('aria-label',r.label+'，'+statusLabel(r));
      el('option',group,r.label+' · '+statusLabel(r)).value=i;
    }
  }
  $('picker').addEventListener('change',e=>show(Number(e.target.value)));
}
function plot(root,d,active=null){
  root.replaceChildren();
  const w=root.clientWidth||720,h=root.clientHeight||220;
  root.setAttribute('viewBox','0 0 '+w+' '+h);
  const cloud=d.tracks.flatMap(t=>t.points);
  for (const p of d.parts) cloud.push([p.x-1.65,p.y-1.65],[p.x+1.65,p.y+1.65]);
  const xs=cloud.map(p=>p[0]),ys=cloud.map(p=>p[1]);
  const x0=Math.min(...xs),x1=Math.max(...xs),y0=Math.min(...ys),y1=Math.max(...ys);
  const z=Math.max(.01,Math.min((w-58)/(x1-x0),(h-56)/(y1-y0)));
  const X=x=>w/2+(x-(x0+x1)/2)*z,Y=y=>h/2+(y-(y0+y1)/2)*z;
  const interactive=active!==null;
  const g=svg('g',root,{'stroke-linecap':'round','stroke-linejoin':'round'});
  for (const t of d.tracks) {
    const points=t.points.map(([x,y])=>X(x)+','+Y(y)).join(' ');
    const width=Math.max(1,t.width*z);
    svg('polyline',g,{points,fill:'none',stroke:'#0b1d22','stroke-width':width+3});
    const track=svg('polyline',g,{points,fill:'none',stroke:color(t.net),'stroke-width':width,
      'stroke-dasharray':t.layer==='B.Cu'?'5 4':'none'});
    svg('title',track,{},t.net+' · '+t.layer+' · '+t.width+' mm');
  }
  const scale=[10,5,2,1,.5].find(n=>n*z<=w*.15)||.5;
  if (interactive) {
    const x=w-18-scale*z,y=18;
    svg('path',root,{d:'M '+x+' '+(y-3)+' v6 M '+x+' '+y+' h'+scale*z+' m0 -3 v6',stroke:'#a7c0c1',fill:'none'});
    svg('text',root,{x:x+scale*z/2,y:y+14,'font-size':10,'text-anchor':'middle',fill:'#b5cccc'},scale+' mm');
  }
  d.parts.forEach((p,index)=>{
    const x=X(p.x),y=Y(p.y),isTP=p.ref==='TP101',isC=p.ref[0]==='C';
    const node=svg('g',root,{transform:'translate('+x+' '+y+')'});
    if(interactive){
      node.setAttribute('role','button');node.setAttribute('tabindex','0');
      node.setAttribute('aria-label',p.ref+' '+unit(p));node.setAttribute('aria-pressed',index===active);
      node.addEventListener('click',()=>inspect(index));
      node.addEventListener('keydown',e=>{
        if(e.key==='Enter'||e.key===' '){e.preventDefault();inspect(index);
          root.querySelectorAll('[role=button]')[index].focus({preventScroll:true});}
      });
    }
    svg('title',node,{},p.ref+' · '+unit(p)+' · '+p.nets.join(' ↔ '));
    const body=svg('g',node,{transform:'rotate('+(-p.angle)+') scale('+z+')'});
    const halo={stroke:active===index?'#f3c87e':'#7a9f9b','stroke-width':active===index?1.8:1,
      'vector-effect':'non-scaling-stroke',class:'outline',fill:'transparent'};
    if(isTP){
      svg('circle',body,{r:.97,...halo});
      svg('circle',body,{r:.75,fill:'#e3b972'});
      svg('circle',body,{r:.49,fill:'#9e6e39'});
      svg('circle',body,{r:.35,fill:color(p.nets[0])});
    }else{
      const dx=isC?.95:.825,ry=isC?.72:.54;
      svg('rect',body,{x:-1.65,y:-ry-.19,width:3.3,height:2*ry+.38,rx:.2,...halo});
      for(let i=0;i<2;i++){
        const cx=(i===0?-1:1)*dx;
        svg('rect',body,{x:cx-.49,y:-ry,width:.98,height:ry*2,rx:.13,fill:color(p.nets[i])});
        svg('rect',body,{x:cx-.33,y:-ry+.12,width:.66,height:ry*2-.24,rx:.08,fill:'#c3d2cf'});
      }
      svg('rect',body,{x:-dx+.17,y:-ry+.08,width:dx*2-.34,height:ry*2-.16,rx:.05,fill:isC?'#ce9e68':'#243537',stroke:'#0b171a','stroke-width':.045});
      if(isC)svg('rect',body,{x:-.42,y:-ry+.09,width:.84,height:ry*2-.18,fill:'#e2b881'});
      else svg('path',body,{d:'M -.35 0 H .35',stroke:'#5c7a7e','stroke-width':.08});
    }
    const labelY=(p.angle%180===0?1.05:1.8)*z+14;
    const labelSize=interactive?Math.min(13,Math.max(10,z*.68)):10;
    if (interactive||z>10) {
      svg('text',node,{x:0,y:labelY,fill:'#e4f3ed','font-size':labelSize,'text-anchor':'middle'},p.ref);
      if(interactive)svg('text',node,{x:0,y:labelY+15,fill:'#a9c9c8','font-size':11,'text-anchor':'middle'},unit(p));
    }
  });
}
function inspect(index){
  selected=index;
  const d=rows[current].design,part=d.parts[index];
  [...$('parts').children].forEach((b,i)=>b.setAttribute('aria-pressed',i===index));
  $('probe').textContent=part.ref+'  ·  '+part.nets.join(' ↔ ')+'  ·  ('+part.x+', '+part.y+') mm  ·  '+part.angle+'°';
  plot($('map'),d,index);
}
function board(r){
  const d=r.design;
  $('figure').hidden=!d;
  $('legend').replaceChildren();$('parts').replaceChildren();$('map').replaceChildren();
  if(!d)return;
  const nets=uniq(d.parts.flatMap(p=>p.nets));
  for (const net of nets) {
    const tag=el('span',$('legend'),null,'key');
    el('i',tag).style.backgroundColor=color(net);
    el('span',tag,net);
  }
  const layers=uniq(d.tracks.map(t=>t.layer)).join(' / ');
  $('length').textContent=d.parts.length+' 个新增器件 · '+number(d.length)+' mm 走线'+(layers?' · '+layers:'');
  d.parts.forEach((p,i)=>button($('parts'),p.ref+'  '+unit(p),()=>inspect(i)));
  inspect(0);
}
"""
_JS += r"""
function physical(r){
  const area=$('details');
  area.replaceChildren();
  $('evidence').open=false;
  const labels={erc:'ERC',drc:'DRC',opens:'开路',parity:'图板不一致'};
  const summary=[];
  for(const [key,label] of Object.entries(labels)){
    const counts=r.violations[key];
    if(!counts)continue;
    const errors=(counts.error||0)+(counts.other||0),excluded=(counts.excluded_error||0)+(counts.excluded_other||0);
    summary.push(label+' '+errors);
    el('p',area,label+' · 错误及其它 '+errors+' · 警告 '+(counts.warning||0)+' · 排除 '+excluded);
  }
  $('checks').textContent=summary.length?summary.join('　')+'　·　查看检查记录':'无原生检查明细';
  for(const key of ['submitted','saved','observations']){
    if(!r[key])continue;
    const p=el('p',area,{submitted:'交付',saved:'存板',observations:'仿真观测'}[key]+' SHA-256　');
    el('code',p,r[key]);
  }
  if(r.checks.length)el('p',area,'未通过　'+r.checks.map(reason).join('、'));
  if(r.issue)el('p',area,'执行记录　'+reason(r.issue));
  $('evidence').hidden=!area.childElementCount;
}
function stateFor(p){return p?.margin==null?'other':p.margin<0?'bad':'ok';}
function domainCards(r){
  const area=$('domains');area.replaceChildren();
  for(const [key,label] of Object.entries(groups)){
    const metrics=groupMetrics(r,key),m=worstMetric(metrics),p=m?.worst;
    const missing=!m||metrics.some(k=>k.missing);
    const incomplete=missing&&!(p?.margin<0);
    const buttonNode=button(area,null,()=>{
      domain=key; updateConditions(r);
    },'domain '+(incomplete?'other':stateFor(p)));
    buttonNode.dataset.group=key;
    el('span',buttonNode,label);
    el('div',buttonNode,incomplete?'未决':signed(p.margin)+suffix(m),'delta');
    el('small',buttonNode,incomplete?'缺少完整观测':m.label+' · 最差裕量');
  }
}
function table(r){
  const points=groupMetrics(r,domain);
  $('measure').replaceChildren();
  for(const m of points){
    const p=corner<0?m.worst:m.points[corner];
    const tr=el('tr',$('measure'));
    const unknown=corner<0&&m.missing;
    el('td',tr,m.label+(unknown?' *':''));
    el('td',tr,limits(m));
    el('td',tr,p?.value==null?'—':number(p.value)+suffix(m));
    el('td',tr,p?.margin==null?'未决':signed(p.margin)+suffix(m),'delta '+stateFor(p));
    const cell=el('td',tr);
    if(corner<0 && p){
      button(cell,two(p.index+1),()=>{corner=p.index;updateConditions(r);});
    }else cell.textContent=p?two(p.index+1):'—';
  }
  if(corner<0){
    $('casehint').textContent='每项显示最差观测值。点击工况编号查看同一组测量。'+(points.some(m=>m.missing)?' * 部分工况未决。':'');
  }else{
    const c=r.cases[corner];
    $('casehint').textContent='工况 '+two(corner+1)+' · 源阻 '+number(c.source_ohm)+' Ω · 负载 '+number(c.load_ohm/1e6)+' MΩ · 新增 R × '+number(c.r_factor)+' · C × '+number(c.c_factor);
  }
}
function updateConditions(r){
  for(const node of $('domains').children) node.setAttribute('aria-pressed',node.dataset.group===domain);
  const metrics=groupMetrics(r,domain);
  [...$('cases').children].forEach((b,i)=>{
    b.setAttribute('aria-pressed',i===corner+1);
    if(!i)return;
    const flags=metrics.map(m=>stateFor(m.points[i-1]));
    b.className=flags.includes('bad')?'bad':flags.includes('other')?'other':'ok';
  });
  table(r);
}
function electrical(r){
  $('electric').hidden=!r.metrics.length;
  if(!r.metrics.length)return;
  const failed=r.metrics.find(m=>m.worst?.margin<0);
  domain=failed?failed.key.split('_')[0]:'mon';
  corner=-1;
  $('ncase').textContent=r.cases.length+' 个工况'+(r.ngspice?' · ngspice '+r.ngspice:'');
  domainCards(r);
  $('cases').replaceChildren();
  button($('cases'),'各项最差',()=>{corner=-1;updateConditions(r);});
  r.cases.forEach((c,i)=>{
    const isNominal=c.r_factor===1&&c.c_factor===1;
    const b=button($('cases'),two(i+1)+(isNominal?' 标称':''),()=>{corner=i;updateConditions(r);});
    b.setAttribute('aria-label','工况 '+two(i+1)+(isNominal?' 标称':''));
  });
  updateConditions(r);
}
function show(index){
  current=index;
  const r=rows[index];
  buttons.forEach((b,i)=>b.setAttribute('aria-current',i===index));
  $('picker').value=index;
  $('kicker').textContent=roles[r.role]+'   /   '+r.name;
  $('title').textContent=r.label;
  $('status').className='tag '+tone(r.status);
  $('status').textContent=statusLabel(r);
  const note=problem(r);
  $('problem').hidden=!note;
  $('problem').textContent=note;
  $('problem').className='callout '+tone(r.status);
  board(r); physical(r); electrical(r);
}
function diagrams(){
  [...$('twins').querySelectorAll('svg')].forEach((node,i)=>plot(node,compareRows[i].design));
}
function compare(){
  $('twins').replaceChildren();
  const table=$('comparison');table.replaceChildren();
  const heading=el('tr',el('thead',table));
  el('th',heading,'指标');
  compareRows.forEach(r=>{
    const box=el('div',$('twins'),null,'board');
    el('h3',box,r.label);
    const pic=svg('svg',box,{class:'map',role:'img','aria-label':r.label+'局部示意'});
    svg('title',pic,{},r.label);
    el('p',box,summary(r.design));
    el('th',heading,r.label);
  });
  const body=el('tbody',table);
  function line(label,get){
    const tr=el('tr',body);el('td',tr,label);
    compareRows.forEach(r=>el('td',tr,get(r)));
  }
  line('结果',statusLabel);
  line('新增走线',r=>number(r.design.length)+' mm');
  const options=[
    ['mon_gain','监测增益'],['mon_t95_ms','监测 t95'],['mon_ripple_mv_pp','监测纹波'],
    ['ctrl_t95_ms','原功能 t95'],['ctrl_ripple_mv_pp','原功能纹波'],['fault_current_ma','短路电流']
  ];
  for(const [key,label] of options)line(label,r=>{
    const m=r.metrics.find(v=>v.key===key);
    return m?.worst&&!m.missing?number(m.worst.value)+suffix(m):'—';
  });
  $('dialog').showModal();
  diagrams();
}
navigation();
show(Math.max(0,rows.findIndex(r=>r.role==='witness' && r.design)));
$('compare').hidden=compareRows.length!==2;
$('compare').addEventListener('click',compare);
$('close').addEventListener('click',()=>$('dialog').close());
window.addEventListener('resize',()=>{
  if(rows[current].design)plot($('map'),rows[current].design,selected);
  if($('dialog').open)diagrams();
});
"""
