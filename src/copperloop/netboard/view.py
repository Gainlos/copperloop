"""Offline, paired schematic explorer for the audited lever design study.

The drawings show only the four threshold branches. Their nominal node voltages
are descriptive. All worst-case decisions come from the caller's saved margins.
"""

import base64
import hashlib
import json
import math

from ..leverlab import fixture
from ..netwindow import nodes
from ..transferlab.contract import need

RAILS = {"V5": 5, "V12": 12, "GND": 0}
PIN_NAMES = ("R4.1", "R7.2", "R6.1")


def _network(row):
    source, drain, rail = row["topology"]
    _, r4, r6 = row["design"]
    return {
        "R4": (source, "LOW", r4),
        "R5": ("LOW", "GND", 6040),
        "R6": (rail, "HIGH", r6),
        "R7": ("HIGH", drain, 6040),
    }


def _nominal(branches):
    """Solve both reference nodes simultaneously, including parallel branches."""
    diag = {"LOW": 0.0, "HIGH": 0.0}
    rhs = diag.copy()
    bridge = 0.0
    for a, b, ohms in branches.values():
        g = 1 / ohms
        for x, y in ((a, b), (b, a)):
            if x in diag:
                diag[x] += g
                if y in RAILS:
                    rhs[x] += g * RAILS[y]
        if a in diag and b in diag:
            bridge += g
    det = diag["LOW"] * diag["HIGH"] - bridge**2
    need(det > 0, "floating threshold")
    return {
        x: (rhs[x] * diag[y] + bridge * rhs[y]) / det for x, y in (("LOW", "HIGH"), ("HIGH", "LOW"))
    }


def _drawing(row):
    branches = _network(row)
    volts = _nominal(branches)
    joined = [r for r, (a, b, _) in branches.items() if {a, b} == {"LOW", "HIGH"}]
    title = "，".join(f"{r} 连接 {a} 与 {b}" for r, (a, b, _) in branches.items())
    tags = [f'<svg viewBox="0 0 416 258" role="img" aria-label="{title}"><title>{title}</title>']

    def wire(path):
        tags.append(f'<path class="wire" d="{path}"/>')

    def label(x, y, s, css="spec", anchor="middle"):
        tags.append(f'<text x="{x}" y="{y}" text-anchor="{anchor}" class="{css}">{s}</text>')

    def res(ref):
        a, b, value = branches[ref]
        tags.append(f'<g class="branch" data-resistor="{ref}" data-one="{a}" data-two="{b}">')
        val = f"{value / 1000:g}k"
        if ref in joined:
            # Pin 1 is on HIGH for either horizontal part. If both are present
            # the two resistors are in parallel and must not cross either rail.
            y = 129 if len(joined) == 1 else (109 if ref == "R4" else 149)
            wire(f"M102 129V{y}H180M236 {y}H314V129")
            tags.append(f'<rect x="180" y="{y - 8}" width="56" height="16"/>')
            label(208, y - 17, f"{ref}  {val}")
        else:
            x = 102 if ref in ("R4", "R5") else 314
            if a in RAILS:
                label(x, 21, a, "rail")
                wire(f"M{x - 10} 28h20 M{x} 28V53 M{x} 99V129")
                y = 76
            else:
                wire(f"M{x} 129V159 M{x} 205V226 M{x - 13} 226h26 M{x - 8} 232h16 M{x - 3} 238h6")
                y = 182
            tags.append(f'<rect x="{x - 8}" y="{y - 23}" width="16" height="46"/>')
            dx, align = (-21, "end") if x == 102 else (21, "start")
            label(x + dx, y - 3, ref, "spec", align)
            label(x + dx, y + 14, val, "value", align)
        tags.append("</g>")

    for ref in branches:
        res(ref)
    for key, x, lx in (("LOW", 102, 48), ("HIGH", 314, 368)):
        dx = -16 if key == "LOW" else 16
        wire(f"M{x} 129h{dx}")
        tags.append(f'<circle cx="{x}" cy="129" r="4.3"/>')
        label(lx, 124, key, "rail")
        label(lx, 143, f"{volts[key]:.3f} V", "value")
    tags.append("</svg>")
    return "".join(tags)


def _validate(rows):
    need([v["key"] for v in rows] == [f"N{i:02}" for i in range(1, 14)], "case order")
    need(rows[-1]["feasible"] == rows[0]["feasible"], "duplicated topology count")
    for i, r in enumerate(rows):
        nodes.validate(r["design"], r["topology"])
        need(tuple(r["topology"]) == nodes.TOPOLOGIES[i % 12], "topology order")
        need(type(r["feasible"]) is int and 0 <= r["feasible"] <= 512, "configuration count")
        need(
            len(r["margins"]) == len(fixture.LABELS)
            and all(type(v) in (int, float) and math.isfinite(v) for v in r["margins"]),
            "margin vector",
        )
        need(
            all(type(r[k]) is int and r[k] >= 0 for k in ("segments", "vias"))
            and math.isfinite(r["mm"])
            and r["mm"] >= 0
            and all(type(v) is str for v in r["changed"]),
            "routing",
        )
        versions = [v["version"] for v in r["native"]]
        need(
            len(set(versions)) == len(versions) and all(type(x) is str and x for x in versions),
            "versions",
        )
        for report in r["native"]:
            need(
                all(
                    type(report[k]) is int and report[k] >= 0
                    for k in ("errors", "warnings", "opens")
                ),
                "native counts",
            )


def _hash(text):
    return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


def content(rows) -> str:
    """Render verified counts and stock values without loading external assets."""
    _validate(rows)
    data = dict(rows=rows, pins=PIN_NAMES, ports=nodes.PORTS)
    payload = json.dumps(
        data, sort_keys=True, ensure_ascii=True, separators=(",", ":"), allow_nan=False
    )
    payload = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    js = '"use strict";\nconst data=' + payload + ";\n" + _JS
    drawings = "".join(f'<template id="diagram-{r["key"]}">{_drawing(r)}</template>' for r in rows)
    csp = f"default-src 'none'; script-src 'sha256-{_hash(js)}'; style-src 'sha256-{_hash(_CSS)}'; form-action 'none'; base-uri 'none'"
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{csp}">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>布线与电气验证 · CopperLoop</title>"
        f"<style>{_CSS}</style></head><body>{_HTML}{drawings}<script>{js}</script></body></html>"
    )


_HTML = """
<header>
 <div class="brand"><svg width="29" height="29" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.8" aria-hidden="true"><path d="M26 9V4H11L4 11V28H20L27 21V15H15L11 19"/><circle cx="10" cy="20" r="2.3"/><circle cx="26" cy="10" r="2.3"/></svg>CopperLoop</div>
 <span class="eyebrow">VP-AUX <span class="wide"> / 手柄检测电路</span></span>
</header>
<main>
 <section class="intro">
  <div><h1>布线过检，电气达标了吗？</h1>
   <p>同一块手柄检测板，改变三个端子的接法和三颗电阻。对照 KiCad 检查与 4,096 组仿真工况。</p></div>
  <div class="summary">
   <div><strong id="nativeCount"></strong><span>双版布线通过</span></div>
   <div><strong id="variantCount"></strong><span>样板电气合格</span></div>
  </div>
 </section>
 <section class="toolbar">
  <div class="quick">
   <button id="example">同接法，换阻值</button>
   <button id="coupled">两路分压耦合</button>
   <button id="sparse">可行选型对照</button>
  </div>
  <button id="swap" aria-label="交换 A 与 B">A ⇄ B</button>
 </section>
 <section class="boards" aria-label="两组接法对照">
  <article id="panelA"></article><article id="panelB"></article>
 </section>
 <p class="legend">图中仅绘制 R4 至 R7 的参考网络，阻值单位为 kΩ。LOW 和 HIGH 标出标称电压。切换端子会载入对应接法的存档选型，阻值也可能变化。</p>
 <section class="focus" aria-live="polite">
  <div><span class="eyebrow">电气判定</span><h2 id="topic"></h2><p id="finding"></p></div>
  <div><label for="metric">查看最坏余量</label><select id="metric"></select></div>
 </section>
 <section class="detail">
  <article class="metrics">
   <h2>十项最坏余量</h2>
   <p>点选检查项查看判定依据。负值表示超限，不同单位的余量不可直接比较。</p>
   <div id="readings"></div>
  </article>
  <article class="native">
   <h2>布线与原生检查</h2>
   <p>布线通过要求两个版本都没有错误和未连接项。警告单列。</p>
   <div id="checks"></div>
  </article>
 </section>
 <section class="gallery">
  <div class="row">
   <div><span class="eyebrow">选型空间</span><h2>12 种接法各有多少可行选型？</h2></div>
   <div class="switch" aria-label="载入接法位置" role="group">
    <button data-target="A">载入 A</button><button data-target="B">载入 B</button>
   </div>
  </div>
  <p id="coverage"></p>
  <div id="networkGrid"></div>
  <p>每种接法枚举 R1、R4、R6 各 8 档阻值，共 512 组。柱长按同一分母绘制。N13 沿用 N01 的接法，单列作反例，不重复计入接法统计。</p>
 </section>
 <footer>
  <div><h3>仿真范围</h3><p>七颗电阻的 ±1% 偏差、两路电源的上下限和八种接点状态组合成 4,096 组离散工况。每项取适用工况中的最小余量，零值视为合格。</p></div>
  <div><h3>读图方法</h3><p>图示采用 5 V、12 V 标称电源，按两个参考节点联立求解。R5、R7 固定为 6.04 kΩ。R1 连接 12 V 电源与手柄输入，位于图外。</p></div>
  <div><h3>结论边界</h3><p>所有结果来自同一开发样板的离线仿真和存档记录。没有独立产品盲测或实物验证，不提供制造、车辆安全或可靠性判断。</p></div>
 </footer>
</main>
"""
_CSS = """
:root{font:15px/1.62 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;--mono:ui-monospace,Menlo,"PingFang SC","Microsoft YaHei",monospace;--teal:#02685c;--gray:#546866;--line:#d7dfd9;--orange:#a34213;color:#142f31;background:#f4f5ef;font-variant-numeric:tabular-nums}
*{box-sizing:border-box}
body,p,h1,h2,h3{margin:0}
main,header{max-width:1310px;padding:0 clamp(14px,4vw,55px);margin:auto}
header,.brand,.intro,.summary,.toolbar,.quick,.select,.badges,.focus,.row,.pins,.switch,.stats,.network>div{display:flex;align-items:center;gap:14px}
header,.intro,.toolbar,.select,.focus,.row,.network>div{justify-content:space-between}
header{border-bottom:1px solid var(--line);padding-block:18px}
.brand{gap:9px;font:700 19px/1.2 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif;letter-spacing:-.75px}
.brand svg{color:#00816b}
.eyebrow,label{font-size:12px;font-weight:620;letter-spacing:.08em;color:var(--teal)}
.intro{margin:26px 0 22px;flex-wrap:wrap}
h1{font-size:clamp(28px,3vw,39px);line-height:1.3;letter-spacing:-.045em;font-weight:670}
h2{font-weight:625;letter-spacing:-.025em;font-size:clamp(19px,1.8vw,23px);line-height:1.4}
h3{font-size:16px;font-weight:620}
p{color:var(--gray);font-size:14px;margin-top:6px}
.summary{gap:23px}
.summary div+div{border-left:1px solid var(--line);padding-left:23px}
.summary strong{font:600 28px/1.35 var(--mono);letter-spacing:-.06em;color:var(--teal)}
.summary div+div strong{color:var(--orange)}
.summary span{display:block;color:var(--gray);font-size:13px}
button,select{cursor:pointer;border:0;background:none;font:inherit;font-weight:550;color:inherit;border-radius:7px;line-height:1.4;min-width:0}
button{padding:9px 13px}
button:hover{background:#e0eee6;color:#044d41}
button:focus-visible,select:focus-visible{outline:3px solid #de8326;outline-offset:-2px}
select{background:white;border:1px solid var(--line);font-size:14px;padding:8px 16px 8px 9px}
.toolbar{margin-bottom:12px;gap:10px}
.quick,.switch{background:#e4e9e3;border-radius:10px;gap:2px;padding:4px;font-size:14px}
.quick [aria-pressed=true],.switch [aria-pressed=true]{color:var(--teal);background:white;box-shadow:0 1px 4px #27342d1c}
#swap{font:600 14px var(--mono);border:1px solid #c6d4ce;color:var(--teal);padding:11px 15px}
.boards,.detail,footer{display:grid;gap:17px;grid-template-columns:repeat(2,minmax(0,1fr))}
article,.gallery,.focus{background:white;border:1px solid var(--line);border-radius:16px;min-width:0}
.boards article{padding:0 0 16px}
.select{padding:14px 18px;gap:8px;flex-wrap:wrap}
.select label{display:flex;align-items:center;gap:10px;font:640 18px/1 var(--mono)}
.select select{font:600 15px var(--mono);padding-block:8px;color:#1d3938}
.badges{gap:6px;font-size:12px;font-weight:570;flex-wrap:wrap}
.badges span{color:var(--teal);background:#e4f4eb;white-space:nowrap;border-radius:6px;padding:5px 8px}
.badges span.fail{color:var(--orange);background:#fff0e6}
.badges span.unknown{color:var(--gray);background:#f2f3ec}
.diagram{background:radial-gradient(#a9c7bb20 1px,transparent 1px) 0 0/17px 17px,#102b30}
.diagram svg{display:block;width:100%;height:auto;max-height:277px;overflow:visible}
.diagram text{font:600 15px var(--mono);fill:#faf8ec}
.diagram .value{font:14px var(--mono);fill:#c5dbd8}
.diagram .wire{fill:none;stroke:#66cbb4;stroke-width:2.1;stroke-linejoin:round;stroke-linecap:round}
.diagram circle{fill:#8ae8cf}
.diagram rect{fill:#244f4e;stroke:#bee7d5;stroke-width:2}
.diagram [data-resistor=R4] rect,.diagram [data-resistor=R6] rect{stroke:#fbd889;fill:#544537}
.diagram text.rail{fill:#8ee8cd;font-weight:640}
.diagram .highlight rect{stroke:#ffca54;stroke-width:4}
.diagram .highlight .wire{stroke:#ffca54;stroke-width:3.5}
.diagram .highlight text{fill:#ffdc8b}
.stats{padding:13px 18px 10px;gap:10px 18px;flex-wrap:wrap;justify-content:space-between}
.stats span{font:13px var(--mono);color:var(--gray)}
.stats b{margin-left:5px;color:#183431;font-weight:630}
.pins{margin-inline:18px;gap:7px;display:grid;grid-template-columns:repeat(3,minmax(0,auto))}
.pin>span{display:block;font:12px var(--mono);color:var(--gray);padding:3px 0 6px}
.pin>div{display:flex;border-radius:7px;padding:3px;background:#f2f5f1}
.pin button{flex:1;font:600 13px var(--mono);padding:8px 5px}
.pin [aria-pressed=true]{color:white;background:#146b5e}
.legend{font-size:13px;line-height:1.65;margin:12px 2px 15px}
.focus{background:#e6f2ec;border-color:#c4ddd4;padding:19px 24px;gap:20px;margin:16px 0;color:#114e41}
.focus h2{font-size:21px;margin-top:3px}
.focus p{color:#365f57}
.focus.risk{background:#fff1e4;border-color:#f1d9be;color:#854126}
.focus.risk .eyebrow,.focus.risk label{color:#985028}
.focus.risk p{color:#744a39}
.focus label,.focus select{display:block}
.focus select{margin-top:5px;min-width:175px}
.detail article,.gallery{padding:clamp(16px,2vw,27px)}
.detail p,.gallery p{font-size:13px}
#readings,#checks{margin-top:15px}
.line{display:grid;grid-template-columns:1.35fr .4fr 1fr 1fr;gap:6px;font-size:13px;align-items:center;width:100%;border-top:1px solid #e7ece8;text-align:left;line-height:1.35;padding:10px 8px;border-radius:0;font-weight:450}
.line>span{overflow-wrap:anywhere}
.line span:nth-child(n+3){font:13px var(--mono);text-align:right}
.line span:nth-child(2),.head{color:var(--gray)}
.line.bad,.negative{color:var(--orange)}
.line[aria-pressed=true]{font-weight:600;border-radius:7px;background:#e8f4ee;color:#104e46}
.line[aria-pressed=true].bad{color:var(--orange);background:#fff0e6}
#checks .line{grid-template-columns:1.1fr 1fr 1fr}
#checks .line span:nth-child(n+2){text-align:right;font:13px var(--mono);line-height:1.35;color:inherit}
#checks .line .negative{color:var(--orange)}
#checks .version{font:600 12px var(--mono);background:#eff4ef;color:#3c5954;border:0;border-radius:7px;margin:9px 0 4px;padding:9px}
.gallery{margin-top:18px}
.switch button{white-space:nowrap}
#networkGrid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:9px;margin:18px 0}
.network{border:1px solid var(--line);font:14px var(--mono);padding:12px;text-align:left;overflow:hidden}
.network b{font-weight:600;color:var(--teal)}
.network.small b{color:var(--orange)}
.network span{display:block;color:var(--gray);font:12px var(--mono);margin:9px 0 6px}
.network svg{display:block;width:100%;height:6px;border-radius:3px;background:#e0e9e6;fill:#177e67}
.network[aria-pressed=true]{border-color:#127160;background:#ecf8f1;box-shadow:inset 0 0 0 1px #127160}
footer{grid-template-columns:repeat(3,1fr);margin:27px 2px 44px;gap:28px}
footer p{font-size:13px;line-height:1.7}
@media(max-width:1030px){
 .pin button{font-size:12px;padding:8px 3px}.pins{margin-inline:12px}.stats{padding-inline:12px;gap:8px}
 .stats span{font-size:12px}.select{padding-inline:13px}.detail .line{padding-inline:4px}
 .line span:nth-child(n+3){font-size:12px}.line{gap:4px}
 .summary{gap:18px}.summary div+div{padding-left:18px}
 .summary span{display:inline;margin-left:7px}.summary strong{font-size:24px}
}
@media(max-width:810px){
 .intro{margin-block:20px 15px}.boards,.detail{gap:12px}.boards article{padding-bottom:11px}
 .pins{margin-inline:9px;gap:4px}.pin button{font-size:11px}.pin>div{padding:2px}
 .stats{padding-inline:9px;gap:6px}.stats span{font-size:11px}
 .select{padding:11px;gap:6px}.select label{gap:6px}.badges span{padding:5px 6px}
 #networkGrid{grid-template-columns:repeat(3,minmax(0,1fr))}
 .detail{grid-template-columns:minmax(0,1fr)}
 .detail .line span:nth-child(n+3){font-size:13px}
 footer{gap:16px;grid-template-columns:minmax(0,1fr)}
}
@media(max-width:690px){
 .boards{grid-template-columns:minmax(0,1fr)}
 .select{padding:12px 15px}.select label{gap:10px}.pins{margin-inline:14px;gap:6px}
 .pin button{font-size:12px;padding-inline:4px}.stats{padding-inline:14px}.stats span{font-size:12px}
 .focus,.row{flex-wrap:wrap;gap:12px}.focus{padding:16px}.focus select{min-width:0;margin-top:0}
 .focus>div:last-child{display:flex;align-items:center;gap:7px}
 .toolbar{gap:6px}.quick{flex-wrap:wrap;font-size:13px}.quick button{padding:9px}
 #swap{white-space:nowrap;padding:10px 9px}#networkGrid{grid-template-columns:repeat(2,minmax(0,1fr))}
}
@media(max-width:510px){
 h1{font-size:clamp(23px,7vw,28px)}.focus select{padding-right:5px}
 main{padding-inline:10px}.wide{display:none}.intro{margin-inline:3px}.intro p,.focus p{font-size:13px}
 .summary span{display:block;margin-left:0;font-size:12px}.summary div+div{padding-left:17px}
 .quick{display:flex;flex:1;flex-wrap:nowrap;justify-content:space-between}
 .quick button{padding:7px 4px;font-size:12px;flex:1}
 .focus h2{font-size:18px}.focus{margin-block:12px}.legend{font-size:12px}
 .detail article{padding:14px}.line,#checks .line span:nth-child(n+2),.detail .line span:nth-child(n+3){font-size:12px}
 .network{padding:10px}.network span{font-size:11px}.network>div{gap:4px}
}
@media(max-width:375px){
 .stats{padding-inline:8px}.stats span{font-size:11px}.stats b{margin-left:3px}
 .pins{margin-inline:8px;gap:3px}.pin button{font-size:11px;padding-inline:3px}
 .select{padding:10px}.select label{font-size:15px;gap:5px}.select select{font-size:13px}
 .badges{font-size:11px;gap:4px}
 .quick button{font-size:11px;padding-inline:2px}
 .line,#checks .line span:nth-child(n+2),.detail .line span:nth-child(n+3){font-size:11px}
 .detail article{padding:13px 9px}.line{gap:2px}
 .network{font-size:12px;padding-inline:7px}.network span{font-size:10px}.summary strong{font-size:21px}
}
"""
_JS = r"""
const {rows,pins,ports}=data;
const $=id=>document.getElementById(id);
const names=["按下 · 下限","按下 · 上限","释放","开路","短路","低阻桥接","外部注入","故障接点电流","共模电压","电阻功耗"];
const unit=i=>i===7?"µA":i===9?"mW":"mV";
const axes=["R1","R4","R6"];
const offers=rows.slice(0,12);
const selection={A:rows[12],B:rows[0]};
let target="A",metric=7;
const quick={example:[12,0,7],coupled:[6,4,0],sparse:[2,3,0]};
function node(root,tag,text,css) {
  const el=document.createElement(tag);
  if(text!==null)el.textContent=text;
  if(css)el.className=css;
  root.append(el);return el;
}
const equal=(a,b)=>a.every((v,i)=>v===b[i]);
const qualified=r=>r.margins.every(v=>v>=0);
const tested=r=>r.native.length===2;
const routed=r=>tested(r)&&r.native.every(v=>v.errors===0&&v.opens===0);
const fmt=v=>v.toLocaleString("zh-CN");
const volts=(v,n=3)=>(v<0?"−":"")+Math.abs(v).toFixed(n);
const press=(b,on)=>b.setAttribute("aria-pressed",String(on));
const selected=key=>rows.find(r=>r.key===key);

function updateCount() {
  const n=rows.filter(tested).length;
  $("nativeCount").textContent=n?rows.filter(routed).length+" / "+n:"待核验";
  $("variantCount").textContent=rows.filter(qualified).length+" / "+rows.length;
  const valid=offers.filter(r=>r.feasible>0).length;
  const total=offers.reduce((s,r)=>s+r.feasible,0);
  $("coverage").textContent=valid+" 种接法存在可行解，"+fmt(512*offers.length)+" 组阻值组合中有 "+fmt(total)+
    " 组通过全部十项电气检查。下方按 R4.1、R7.2、R6.1 排列网络。";
}

function choose(side,row) {
  selection[side]=row;
  const failed=row.margins.findIndex(v=>v<0);
  if(failed!==-1)metric=failed;
  render();
}
function setupPanel(side) {
  const panel=$("panel"+side),head=node(panel,"div",null,"select");
  const label=node(head,"label",side);
  const drop=node(label,"select",null);drop.id="case"+side;
  drop.setAttribute("aria-label","选择样板 "+side);
  for(const r of rows)node(drop,"option",r.key).value=r.key;
  drop.onchange=()=>choose(side,selected(drop.value));
  node(head,"div",null,"badges");
  node(panel,"div",null,"diagram");
  node(panel,"div",null,"stats");
  const strip=node(panel,"div",null,"pins");
  pins.forEach((pin,i)=>{
    const cell=node(strip,"div",null,"pin");
    node(cell,"span",pin);
    const group=node(cell,"div",null);
    group.setAttribute("role","group");
    group.setAttribute("aria-label",side+" · "+pin);
    for(const net of ports[i]) {
      const b=node(group,"button",net);
      b.dataset.pin=pin;b.dataset.net=net;
      b.onclick=()=>{
        const top=selection[side].topology.slice();
        if(top[i]===net)return;
        top[i]=net;
        choose(side,offers.find(row=>equal(row.topology,top)));
      };
    }
    const mark=active=>panel.querySelector('[data-resistor="'+pin.split(".")[0]+'"]')?.classList.toggle("highlight",active);
    cell.onmouseenter=()=>mark(true);cell.onmouseleave=()=>mark(false);
    cell.onfocusin=()=>mark(true);cell.onfocusout=()=>mark(false);
  });
}
function showPanel(side) {
  const r=selection[side],panel=$("panel"+side);
  $("case"+side).value=r.key;
  const badges=panel.querySelector(".badges");
  badges.replaceChildren();
  node(badges,"span",tested(r)?routed(r)?"布线通过":"布线未过":"布线待核验",tested(r)?routed(r)?"":"fail":"unknown");
  const misses=r.margins.filter(v=>v<0).length;
  node(badges,"span",misses?misses+" 项电气超限":"电气通过",misses?"fail":"");
  panel.querySelector(".diagram").replaceChildren($("diagram-"+r.key).content.cloneNode(true));
  const stats=panel.querySelector(".stats");
  stats.replaceChildren();
  axes.forEach((name,i)=>node(node(stats,"span",name),"b",fmt(r.design[i])+" Ω"));
  panel.querySelectorAll("[data-pin]").forEach(b=>press(b,b.dataset.net===r.topology[pins.indexOf(b.dataset.pin)]));
}
function reason(r,i) {
  const v=r.margins[i];
  const label=r.key+" ";
  if(i===7)return label+"峰值 "+volts((5000-v)/1000)+" mA";
  if(i===9)return label+"峰值 "+volts(100-v)+" mW";
  if(i===8)return label+"最小压差 "+volts(2+v/1000)+" V";
  return label+"最小压差 "+volts(v+15)+" mV";
}
function explain() {
  $("metric").value=metric;
  const {A,B}=selection;
  const bad=[...new Set([A,B].filter(r=>r.margins[metric]<0))];
  const topic=names[metric];
  const prefix=bad.length&&bad.every(routed)?"布线通过，":"";
  $("topic").textContent=prefix+(bad.length?bad.map(r=>r.key).join("、")+" 的"+topic+"超限":topic+"均达标");
  $("topic").closest(".focus").classList.toggle("risk",bad.length>0);
  const rule=metric===7?"故障接点电流上限为 5 mA。":metric===9?"单颗电阻功耗上限为 100 mW。":
    metric===8?"输入电压须比供电电压低至少 2 V。":"该项要求最小压差不低于 15 mV。";
  const same=equal(A.topology,B.topology);
  const detail=A.key===B.key?"当前两侧为同一样板。":same?"两侧接法相同，选用阻值不同。":
    equal(A.design,B.design)?"两侧阻值相同，接法不同。":"两侧接法和阻值均有变化。";
  $("finding").textContent=rule+[...new Set([A,B])].map(r=>reason(r,metric)).join("，")+"。"+detail;
  for(const b of $("readings").querySelectorAll("button"))press(b,Number(b.dataset.index)===metric);
}
function line(root,cells,css="",button=false) {
  const row=node(root,button?"button":"div",null,"line "+css);
  for(const v of cells)node(row,"span",v);
  return row;
}
function measurements() {
  const {A,B}=selection,root=$("readings");root.replaceChildren();
  line(root,["检查项","单位","A · "+A.key,"B · "+B.key],"head");
  names.forEach((name,i)=>{
    const values=[A.margins[i],B.margins[i]];
    const row=line(root,[name,unit(i),...values.map(v=>volts(v))],values.some(v=>v<0)?"bad":"",true);
    row.dataset.index=i;
    values.forEach((v,j)=>{
      const span=row.children[2+j];
      span.title=v.toFixed(6)+" "+unit(i);
      if(v<0)span.classList.add("negative");
    });
    row.onclick=()=>{metric=i;explain();};
  });
}
function geometry() {
  const {A,B}=selection,root=$("checks");root.replaceChildren();
  line(root,["项目","A · "+A.key,"B · "+B.key],"head");
  for(const [label,read] of [
    ["线段",r=>r.segments],["过孔",r=>r.vias],["线长 / mm",r=>r.mm.toFixed(3)],
    ["重布网络",r=>r.changed.join(" · ")||"无"]
  ])line(root,[label,read(A),read(B)]);
  const versions=new Set([...A.native,...B.native].map(r=>r.version));
  for(const version of versions) {
    node(root,"div","KiCad "+version,"version");
    for(const [label,k] of [["错误","errors"],["未连接","opens"],["警告","warnings"]]) {
      const counts=[A,B].map(r=>r.native.find(t=>t.version===version)?.[k]??"—");
      const row=line(root,[label,...counts]);
      counts.forEach((n,i)=>{if(n>0)row.children[i+1].className="negative";});
    }
  }
  if(!versions.size)node(root,"p","尚无 KiCad 复核结果。");
}
function gallery() {
  for(const b of document.querySelectorAll("[data-target]"))press(b,b.dataset.target===target);
  for(const b of document.querySelectorAll("[data-load]"))
    press(b,equal(selected(b.dataset.load).topology,selection[target].topology));
}
function render() {
  for(const [id,[a,b]] of Object.entries(quick))press($(id),selection.A===rows[a]&&selection.B===rows[b]);
  showPanel("A");showPanel("B");measurements();explain();geometry();gallery();
}
function setup() {
  setupPanel("A");setupPanel("B");updateCount();
  names.forEach((name,i)=>node($("metric"),"option",name).value=i);
  $("metric").onchange=()=>{metric=Number($("metric").value);explain();};
  $("swap").onclick=()=>{[selection.A,selection.B]=[selection.B,selection.A];render();};
  for(const [id,[a,b,i]] of Object.entries(quick))
    $(id).onclick=()=>{selection.A=rows[a];selection.B=rows[b];metric=i;render();};
  for(const b of document.querySelectorAll("[data-target]"))
    b.onclick=()=>{target=b.dataset.target;gallery();};
  for(const r of offers) {
    const cell=node($("networkGrid"),"button",null,"network"+(r.feasible?"":" small"));
    cell.dataset.load=r.key;
    const top=node(cell,"div",r.key);
    node(top,"b",r.feasible+" / 512");
    node(cell,"span",r.topology.join(" · "));
    const ns="http://www.w3.org/2000/svg";
    const svg=document.createElementNS(ns,"svg"),bar=document.createElementNS(ns,"rect");
    svg.setAttribute("aria-hidden","true");
    bar.setAttribute("width",(100*r.feasible/512)+"%");bar.setAttribute("height","100%");
    svg.append(bar);cell.append(svg);
    cell.onclick=()=>{choose(target,r);$("panel"+target).scrollIntoView({block:"nearest"});};
  }
  render();
}
setup();
"""
