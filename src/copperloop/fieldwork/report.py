"""Verified offline report for paired, development-only spatial query experiments."""

import base64
import json
import math
from hashlib import sha256
from pathlib import Path

ARMS = ("full", "masked", "obstacle")
JOBS = ("CTL01-cc", "CTL01-pull", "PWR10-cc", "PWR05-pull")


def _relative(point, center):
    return [round(a - b, 6) for a, b in zip(point, center, strict=True)]


def _cell(channel, center):
    """Local projection of the added signal lead and monitor. No board features."""
    x, y, angle = channel["origin"]

    def at(dx, dy):
        dy *= channel["sign"]
        a, b = {0: (dx, dy), 90: (dy, -dx), 180: (-dx, -dy), 270: (-dy, dx)}[angle]
        return _relative((x + a, y + b), center)

    return dict(
        front=_relative(channel["stub"], center) if channel["stub"] is not None else None,
        tap=_relative(channel["tap"], center),
        via=channel["via"],
        bends=[_relative(p, center) for p in channel["bends"]],
        pads=[at(0, 0), at(1.65, 0), at(1.65, 2), at(0, 2)],
        tie=at(1.65, 1),
        probe=at(3.9, 1),
        vertical=angle % 180 == 90,
        resistors=[channel["series_k"], channel["shunt_k"]],
    )


def _inspection(grade):
    native = grade.get("native", {})
    physical = native.get("physical", {})
    first = physical.get("before", {}).get("types", {})
    after = physical.get("after", {})
    changed = {
        key: count - first.get(key, 0)
        for key, count in after.get("types", {}).items()
        if count > first.get(key, 0)
    }
    return dict(
        added=changed,
        errors={k: v["error"] for k, v in after.get("violations", {}).items()},
        checks=physical.get("checks", {}),
        gates=native.get("analysis", {}).get("failed"),
        spice=native.get("spice", {}).get("status"),
        region=grade.get("region", {}).get("margin_mm"),
    )


def _row(name, summary, raw, center):
    item = summary["rows"][name]
    if item["status"] == "disputed" or item.get("identical") is False:
        # Never present one side of an unconfirmed pair as the measured design.
        return dict(
            status="disputed",
            submitted=item["submitted"],
            reason="record_drift",
            observed=item.get("observed", []),
            cells=[],
            calls=[],
            windows=[],
            steps=item["steps"],
            queries=item["queries"],
            lead_mm=None,
            vias=None,
            peak_frame=item["peak_frame"],
            bounds=None,
            inspection={},
            work={},
            pairs=None,
        )
    data = raw["decisions"][name]
    plan = data.get("submission", {})
    channels = plan.get("channels") or []
    windows = []
    calls = []
    for call in data.get("queries", []):
        name_of_tool = call["name"]
        args = call["args"]
        q = dict(
            name=name_of_tool, size=call["size"], offset=args.get("offset"), port=args.get("port")
        )
        if name_of_tool == "window":
            win = dict(
                center=_relative((args["x"], args["y"]), center), radius=round(args["radius"], 6)
            )
            if win not in windows:
                windows.append(win)
            q["window"] = windows.index(win)
        calls.append(q)
    keep = data.get("keepout")
    return dict(
        **{
            k: item.get(k)
            for k in (
                "status",
                "reason",
                "steps",
                "queries",
                "lead_mm",
                "vias",
                "peak_frame",
                "submitted",
            )
        },
        cells=[_cell(c, center) for c in channels],
        calls=calls,
        windows=windows,
        bounds=_relative(keep[:2], center) + _relative(keep[2:], center) if keep else None,
        work=plan.get("work", {}),
        pairs=plan.get("pairs"),
        inspection=_inspection(raw["grades"][name]),
    )


def _payload(summary, raw):
    jobs = []
    for key in JOBS:
        # All coordinates share one local frame per work order. Never export
        # original pads, board extents, query response bodies, IDs or hashes.
        origin = (0.0, 0.0)
        for arm in ARMS:
            name = key + "/" + arm
            r = summary["rows"][name]
            if r.get("identical") is False or r["status"] == "disputed":
                continue
            query = next(
                (
                    q["args"]
                    for q in raw["decisions"][name].get("queries", [])
                    if q["name"] == "window"
                ),
                None,
            )
            if query:
                origin = (query["x"], query["y"])
                break
        attempts = [_row(key + "/" + mode, summary, raw, origin) for mode in ARMS]
        for row in attempts:
            row["moves"] = [
                round(math.dist(a["probe"], b["probe"]), 6)
                for a, b in zip(attempts[0]["cells"], row["cells"], strict=False)
            ]
        test = summary["pairs"].get(key, {})
        jobs.append(
            dict(
                key=key,
                attempts=attempts,
                blocked=test.get("unchanged_blocked"),
                moved=test.get("moved"),
                changed=test.get("masked_changed"),
            )
        )
    totals = {
        k: summary["totals"][k]
        for k in (
            "orders",
            "projects",
            "attempts",
            "submitted",
            "passes",
            "identical",
            "queries",
            "peak_frame",
            "model_calls",
        )
    }
    return dict(jobs=jobs, totals=totals)


def _sha(source):
    return base64.b64encode(sha256(source.encode()).digest()).decode()


def _page(data):
    payload = json.dumps(
        data, allow_nan=False, ensure_ascii=True, sort_keys=True, separators=(",", ":")
    )
    payload = payload.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    policy = (
        "default-src 'none'; base-uri 'none'; form-action 'none'; "
        f"style-src 'sha256-{_sha(_CSS)}'; script-src 'sha256-{_sha(_JS)}'"
    )
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{policy}">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>CopperLoop · 局部几何观测与布局</title>"
        f"<style>{_CSS}</style></head><body>{_BODY}"
        f'<script id="series" type="application/json">{payload}</script>'
        f"<script>{_JS}</script></body></html>\n"
    )


def render(folder: Path, out: Path):
    from . import archive

    summary = archive.load(folder)
    raw = json.loads((folder / "measurements.json").read_bytes())
    page = _page(_payload(summary, raw))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8", newline="\n") as dest:
        dest.write(page)


_BODY = """
<header><div class="wrap line"><div class="brand">
<svg viewBox="0 0 36 36" width="34" height="34" aria-hidden="true">
<rect width="36" height="36" rx="9" fill="#0c3938"/>
<g stroke="#f2c07f" stroke-width="2.5" fill="none"><path d="M25 9H14L8 15v6l6 6h11M24 18H14"/>
<circle cx="25" cy="9" r="2"/><circle cx="25" cy="27" r="2"/></g></svg>
CopperLoop <small>1.6.3</small></div><div class="flag" id="agreement"></div></div></header>
<main class="wrap">
<section class="intro line"><div><p class="over">开发集对照 &nbsp; / &nbsp; MCP 空间查询</p>
<h1>局部几何如何影响布局？</h1>
<p>同一个求解器，在三种观测条件下分别设计监测支路。每次只能提交一次，不提供评分反馈。</p></div>
<div id="totals" class="totals"></div></section>
<nav aria-label="报告视图"><button id="detailNav">工单对比</button><button id="listNav">全部试验 · 12</button></nav>
<section id="detail">
<div class="line chooser"><h2>选择工单</h2><div id="selector" aria-label="工单"></div></div>
<div id="arms" aria-label="观测条件"></div>
<section id="scene"></section>
<section id="findings"></section>
<details id="ledger"><summary id="ledger-name">查询明细</summary><div id="calls"></div></details>
</section>
<section id="list" hidden><div class="line chooser"><h2>逐次验收记录</h2>
<label>验收状态 <select id="filter"><option value="all">全部</option><option value="pass">通过</option>
<option value="rejected">已交付，未通过</option><option value="empty">未提交</option><option value="disputed">有争议</option></select></label></div>
<div id="matrix"></div>
<p class="hint">选择工单名可返回对应布局。引线不含单元内部走线和过孔垂直长度。未提交与验收失败分开记录。</p>
</section>
<section class="scope"><b>如何解读这组对照</b><p>完整观测提供局部障碍、地铜和轮廓。仅板框组仍能读接入点，但会假定轮廓内空闲且已接地。因此差异同时包含信息减少和回退策略的影响。禁布区由完整观测的首个测试点决定。</p>
<p>三块公开开发板中有两单来自同一块板。图中只含新增支路、人工禁布区和查询范围。结果不能用于推断盲测泛化、模型能力、最优布线或 MCP 相对其他协议的优势。</p></section>
<footer>KiCad 10.0.8 &nbsp; · &nbsp; ngspice 44.2 &nbsp; · &nbsp; 固定程序 &nbsp; · &nbsp; 本地归档复核</footer>
<noscript>请在浏览器启用 JavaScript 查看这份离线报告。</noscript>
</main>
"""

_CSS = """
:root{--ink:#16312f;--jade:#0b7060;--bg:#f3f6f4;--line:#d5dfda;--muted:#546b67;--mono:ui-monospace,"SFMono-Regular",Consolas,monospace}
*{box-sizing:border-box}[hidden]{display:none!important}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
h1,h2,h3,p{margin:0}h1{font-size:clamp(26px,3vw,39px);letter-spacing:-.04em;line-height:1.4;font-weight:700;margin:4px 0 7px}h2{font-size:19px}h3{font-size:16px}p{color:var(--muted)}button,select,summary{font:inherit;color:inherit;cursor:pointer}button{padding:0;border:0;background:none}button:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #bc7836;outline-offset:3px}
.wrap{width:min(1176px,93%);margin:auto}header{background:white;border-bottom:1px solid var(--line)}.line,.brand,.totals,nav,#selector,.tools,.legend,.chips,.stage{display:flex;gap:12px;align-items:center}.line{justify-content:space-between}header .line{height:62px}.brand{font-weight:750;font-size:20px;letter-spacing:-.04em;gap:9px}.brand small,code{font:12px var(--mono);letter-spacing:0;color:var(--muted)}.brand small{padding:4px 7px;border-radius:5px;border:1px solid var(--line)}.flag{font-size:13px;color:var(--jade)}
.intro{padding:28px 0 22px;gap:20px}.over{font-size:12px;letter-spacing:.1em;font-weight:600;color:var(--jade)}.totals{gap:0;flex-shrink:0}.total{border-left:1px solid var(--line);padding:0 20px}.total:last-child{padding-right:0}.total small,.neg,.tag,.muted{color:var(--muted);font-size:12px}.total b{display:block;font:600 26px/1.4 var(--mono);letter-spacing:-.04em}
nav{border-bottom:1px solid var(--line);gap:28px}nav button{font-size:15px;font-weight:600;color:var(--muted);border-bottom:3px solid transparent;margin-bottom:-1px;padding:10px 0}nav button[aria-pressed=true]{color:var(--jade);border-color:var(--jade)}
.chooser{margin:19px 0 14px}#selector{gap:6px}#selector button,select{border:1px solid var(--line);background:white;border-radius:7px;padding:6px 13px;font-size:13px}
#selector button[aria-pressed=true]{background:#164c42;color:white;border-color:#164c42}
#arms{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px;margin-bottom:16px}
#arms button,.card,details,.tablebox{border:1px solid var(--line);border-radius:13px;background:white;min-width:0;overflow:hidden}
#arms button{padding:14px 18px;text-align:left}#arms button:hover,#selector button:hover{border-color:#42897a}
#arms button[aria-pressed=true]{border-color:var(--jade);box-shadow:inset 0 0 0 1px var(--jade);background:#e9f4ee}
#arms strong{font-size:16px}#arms p{font-size:13px;margin:7px 0 5px}#arms .muted{font-size:12px}
.ok,.bad,.risk,.neutral{display:inline-block;white-space:nowrap;padding:2px 9px;border-radius:6px;font-weight:550;font-size:12px}
.ok{color:#075c48;background:#d9f0e3}.bad{color:#993627;background:#fde4dc}.risk{color:#88530c;background:#fceccc}.neutral{color:#405a67;background:#e5eff2}
.deck{display:grid;grid-template-columns:minmax(0,1.38fr) minmax(0,1fr);gap:16px}.card{padding:20px}
.canvas{color:#edf7f4;background:#112f30;border-color:#123637;display:flex;flex-direction:column}.canvas .line{gap:6px;flex-wrap:wrap}.tools{border:1px solid #49706e;border-radius:7px;gap:0;padding:2px}.tools button{font-size:12px;padding:4px 9px;color:#bed8d3}
.tools button[aria-pressed=true]{color:#10302f;background:#b1e6d2;border-radius:4px;font-weight:600}
.map{display:flex;position:relative;flex:1;min-height:252px;border:1px solid #335755;border-radius:9px;background:radial-gradient(#345855 .7px,transparent .85px) 0 0/15px 15px;margin:13px 0 11px;overflow:hidden}
.map svg{position:absolute;inset:0;width:100%;height:100%}.legend,.canvas .muted,.canvas label{font-size:12px;color:#c4dbd7}.legend{gap:14px;flex-wrap:wrap}.legend>span:before{content:"";display:inline-block;vertical-align:middle;width:15px;height:3px;background:#64e4c7;margin-right:5px}.legend .window:before{background:none;border-top:2px dashed #7cbbea}.legend .blocked:before{background:#ed7761;height:10px;width:10px}.legend .ghost:before{background:#9aafae}.legend .pad:before{background:#efb473;border-radius:50%;height:9px;width:9px}.canvas label{display:flex;align-items:center;gap:5px}.canvas input{accent-color:#66ddbc;cursor:pointer}.canvas .line:last-child{margin-top:10px;border-top:1px solid #335755;padding-top:9px}
.stage{position:relative;align-items:flex-start;gap:11px;padding:9px 0}.stage+.stage{border-top:1px solid #edf2ef}.stage b{font-weight:600}.stage p{font-size:12px;line-height:1.6}.stage>div{flex:1;min-width:0}.stage .idx{margin-top:2px;color:var(--jade);background:#edf5f1;font:600 12px/24px var(--mono);width:25px;border-radius:6px;text-align:center}.stage strong{font:600 13px var(--mono)}
.compare-pair{margin:24px 0;display:grid;gap:16px}.callout+.line,.callout~.line{margin:10px 0}progress{display:block;width:100%;height:6px;overflow:hidden;border:none;border-radius:8px;background:#e7eeea;accent-color:var(--jade);margin:9px 0 7px}
progress::-webkit-progress-bar{background:#e7eeea}progress::-webkit-progress-value{background:var(--jade);border-radius:8px}progress::-moz-progress-bar{background:var(--jade)}
.callout{padding:12px 15px;border-radius:9px;background:#edf5f0;color:#28574d;font-size:13px;margin-top:8px}
.callout.warn{background:#fcf1de;color:#815221}.callout.alert{background:#fdf0eb;color:#903b2a}
.hint{font-size:13px;margin-top:9px}.scope{border-top:1px solid var(--line);margin-top:23px;padding-top:16px}.scope p{margin-top:4px;font-size:13px}
#findings h2{margin:20px 0 12px}.chips{flex-wrap:wrap;gap:7px;margin-top:10px}.chips span{font-size:12px;color:#6a4033;background:#f9e8e0;border-radius:6px;padding:3px 8px}
table{border-collapse:collapse;width:100%;text-align:left;font-size:13px}th,td{padding:11px 14px;border-bottom:1px solid #e9eeeb}th{font-size:12px;background:#f9fbfa;font-weight:550;color:var(--muted)}tr:last-child td{border-bottom:0}tr:hover td{background:#f5f9f6}td button{color:var(--jade);font-weight:600;text-decoration:underline;text-decoration-color:#98bcb1;text-underline-offset:4px}td small{display:block;color:var(--muted);font-size:12px}tr.current td{background:#eaf4ee}details{margin-top:15px}summary{font-weight:600;padding:14px 18px}#calls .hint{padding:0 14px 12px}footer{padding:13px 0 24px;color:var(--muted);font:12px/1.8 var(--mono)}
@media(max-width:990px){
.intro{flex-wrap:wrap;gap:14px}.total:first-child{border:0;padding-left:0}.total b{font-size:22px}.card{padding:15px}.deck{grid-template-columns:1.05fr 1fr}.legend{gap:8px}
#arms button{padding:12px}#arms strong{font-size:15px}.chooser{flex-wrap:wrap}
th,td{padding:10px 7px}#selector button{padding:6px 9px}
}
@media(max-width:790px){
.deck{grid-template-columns:1fr}.map{min-height:285px}.chooser{gap:7px}#selector{width:100%;display:grid;grid-template-columns:1fr 1fr}
#arms{gap:7px}#arms .line{flex-wrap:wrap;gap:5px}#arms button{padding:10px}#arms p{font-size:12px}
.tablebox table,.tablebox tbody,.tablebox tr,.tablebox td{display:block}.tablebox thead{display:none}.tablebox tr{padding:11px 15px;border-bottom:1px solid var(--line)}.tablebox td{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:3px 0;border:none;flex-wrap:wrap}.tablebox td:before{content:attr(data-key);font-size:12px;color:var(--muted)}.tablebox td small{display:inline}
}
@media(max-width:560px){
.wrap{width:93%}header .line{height:56px}.brand{font-size:18px;gap:6px}.flag{font-size:11px}.brand svg{width:28px}.intro{padding:18px 0 10px}.intro p:last-child{font-size:13px}.total{padding:0 5vw}.total b{font-size:21px}
h2{font-size:17px}.chooser{margin:12px 0}#selector button{padding:6px 3px;font-size:12px}
#arms button{padding:10px 7px}#arms strong{font-size:14px}#arms .muted{font-size:11px}#arms p{margin:7px 0 3px;font-size:11px}#arms button,.card,details,.tablebox{border-radius:10px}
.card{padding:13px}.map{min-height:240px}.tools button{padding:4px 7px}.canvas h3{font-size:15px}.canvas .line{row-gap:9px}.legend{font-size:11px}.stage .line{flex-wrap:wrap;gap:4px}
#calls table{font-size:12px;table-layout:fixed}#calls td,#calls th{overflow-wrap:anywhere;padding:8px 5px}
}
"""

_JS = r"""
(() => {
'use strict';
const data=JSON.parse(document.getElementById('series').textContent),t=data.totals;
const modes=['完整观测','仅板框','追加禁布区'];
const names={'CTL01-cc':'CTL01 · 双路 CC','PWR10-cc':'PWR10 · 双路 CC','CTL01-pull':'CTL01 · GPIO9','PWR05-pull':'PWR05 · SCL'};
const states={pass:['通过','ok'],declined:['未提交','risk'],budget_exhausted:['预算用尽','risk'],
physical_failure:['物理失败','bad'],electrical_failure:['电气失败','bad'],disputed:['有争议','risk'],
forbidden_region:['侵入禁区','bad'],runtime_error:['运行异常','risk'],dependency:['前提缺失','risk'],
invalid_delivery:['交付无效','bad'],unresolved:['未决','risk']};
const diagnostics={clearance:'电气间距',hole_clearance:'孔间距',npth_inside_courtyard:'非镀孔侵入器件区',
pth_inside_courtyard:'镀孔侵入器件区',shorting_items:'短路',solder_mask_bridge:'阻焊桥',tracks_crossing:'走线交叉',
silk_over_copper:'丝印覆盖铜面',starved_thermal:'热焊盘连接不足'};
const $=k=>document.getElementById(k);
const fmt=n=>n==null?'—':n.toLocaleString('en-US',{maximumFractionDigits:6});
const mm=n=>n==null?'—':n.toFixed(3)+' mm';
function el(tag,cls='',txt=null){
  const e=document.createElement(tag);if(cls)e.className=cls;if(txt!==null)e.textContent=txt;return e;
}
const span=(s,c='')=>el('span',c,s), p=(s,c='')=>el('p',c,s);
function box(cls,...children){const e=el('div',cls);e.append(...children);return e}
const badge=r=>span(...(states[r.status]||[r.status,'neutral']));
const press=(e,b)=>e.setAttribute('aria-pressed',String(b));
function button(txt,fn,active=null){
  const b=el('button','',txt);b.onclick=fn;if(active!==null)press(b,active);return b;
}
function table(head,rows){
  const node=el('table'),headers=node.createTHead().insertRow();
  for(const k of head){const h=el('th','',k);h.scope='col';headers.append(h)}
  const body=node.createTBody();
  for(const fields of rows){
    const tr=body.insertRow();
    fields.forEach((value,i)=>{const cell=tr.insertCell();cell.dataset.key=head[i];
      if(value instanceof Node)cell.append(value);else cell.textContent=String(value);
    });
  }
  return node;
}
const size=r=>r.calls.reduce((v,c)=>v+c.size,0);
const amount=(r,tool)=>r.calls.filter(q=>q.name===tool).length;
const pages=(r,index)=>r.calls.filter(c=>c.window===index).length;
const totalsPerArm=i=>data.jobs.map(j=>j.attempts[i]);
const passed=i=>totalsPerArm(i).filter(r=>r.status==='pass').length;
let job=0,mode=0,zoom=true,overlay=true;
$('agreement').textContent=t.identical?'两次回放一致':'存在争议记录';
for(const [k,v] of [['工单 / 板卡',t.orders+' / '+t.projects],['提交 / 尝试',t.submitted+' / '+t.attempts],['MCP 查询',t.queries]]){
  $('totals').append(box('total',el('small','',k),el('b','',v)));
}
function diagram(row,base){
  const canvas=document.createElementNS('http://www.w3.org/2000/svg','svg');
  canvas.setAttribute('aria-label','观测正方形与新增监测线路，不含原板');canvas.setAttribute('role','img');
  const points=[];
  function put(type,attrs,label){
    const e=document.createElementNS(canvas.namespaceURI,type);
    for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);
    if(label!==undefined)e.textContent=label;
    canvas.append(e);
  }
  function region(x,y,w,h,fill,border,weight,dash){
    points.push([x,y],[x+w,y+h]);
    put('rect',{x,y,width:w,height:h,fill,stroke:border,'stroke-width':weight,'stroke-dasharray':dash});
  }
  function dot(point,r,fill,border='none'){
    points.push(point);put('circle',{cx:point[0],cy:point[1],r,fill,stroke:border,'stroke-width':.08});
  }
  function path(ps,color,width,dash='none'){
    points.push(...ps);
    put('polyline',{points:ps.map(x=>x.join(',')).join(' '),fill:'none',stroke:color,
      'stroke-width':width,'stroke-dasharray':dash,'stroke-linecap':'round','stroke-linejoin':'round'});
  }
  function label(pt,txt,size,color){
    put('text',{x:pt[0],y:pt[1],fill:color,'font-size':size,'font-family':'monospace',
        'font-weight':650,'text-anchor':'middle','dominant-baseline':'central'},txt);
  }
  function draw(c,i,ghost){
    const ink=ghost?'#839e9b':'#65dfc0',gold=ghost?'#829894':'#efbb7e';
    const [start,up,down,ground]=c.pads;
    if(c.front)path([c.front,c.tap],ghost?ink:'#f1a254',.2,'.25 .23');
    path([c.tap,...c.bends,start],ink,.20,ghost?'.26 .2':'none');
    path([up,down],ink,.20);path([c.tie,c.probe],ink,.20);
    dot(c.tap,c.via?.30:.16,c.via?gold:ink);
    if(c.via)dot(c.tap,.14,'#112f30');
    for(const [a,b] of [[start,up],[ground,down]]){
      path([a,b],ghost?'#65837f':'#225b52',.66);
      for(const pt of [a,b]){
        points.push(pt);
        const w=c.vertical?.95:.80,h=c.vertical?.80:.95;
        put('rect',{x:pt[0]-w/2,y:pt[1]-h/2,width:w,height:h,fill:gold,rx:.10});
      }
    }
    dot(c.probe,.75,ghost?'#375354':gold,gold);
    if(!ghost)label(c.probe,String(i+1),.75,'#142e2a');
  }
  if(!zoom||(!row.cells.length&&mode===0)){
    row.windows.slice().reverse().forEach((w,i)=>{
      const [x,y]=w.center,r=w.radius;
      region(x-r,y-r,2*r,2*r,'none',i?'#6b8ea7':'#91cefb',.11,i?'.2 .45':'.65 .4');
    });
  }
  if(mode!==0&&base.cells.length&&(overlay||!row.cells.length))base.cells.forEach((c,i)=>draw(c,i,true));
  if(row.bounds){
    const [x,y,x2,y2]=row.bounds;
    region(x,y,x2-x,y2-y,'#b7463b','#ff9a7d',.09,'none');
    path([[x,y],[x2,y2]],'#ffd2ba',.11);path([[x2,y],[x,y2]],'#ffd2ba',.11);
  }
  row.cells.forEach((c,i)=>draw(c,i,false));
  if(!points.length)return box('map',p('本项没有可展示的几何证据。','muted'));
  const xs=points.map(p=>p[0]),ys=points.map(p=>p[1]);
  const xmin=Math.min(...xs),xmax=Math.max(...xs),ymin=Math.min(...ys),ymax=Math.max(...ys);
  const pad=zoom?1.3:.8;
  canvas.setAttribute('viewBox',[xmin-pad,ymin-pad,xmax-xmin+2*pad,ymax-ymin+2*pad].join(' '));
  return box('map',canvas);
}
function plot(r,base){
  const zoomTo=b=>{zoom=b;redraw()};
  const tools=box('tools',button('走线细节',()=>zoomTo(true),zoom),button('观测范围',()=>zoomTo(false),!zoom));
  if(r.status==='disputed'){
    const notice=box('card canvas',el('h3','','暂不展示争议布局'));
    const info=box('compare-pair');
    r.observed.forEach((v,i)=>info.append(box('line',span('第 '+(i+1)+' 次原生验收'),badge({status:v}))));
    notice.append(info,p('两份诊断摘要不一致。这里仅保留各次观测，不将单次记录作为最终判定。','muted'));
    return notice;
  }
  const title=box('line',el('h3','',r.cells.length?'新增支路':'完整观测原方案'),tools);
  const legend=box('legend');
  if(r.cells.length)legend.append(span('新增铜线'),span('测试点 / 焊盘','pad'));
  if(mode!==0&&base.cells.length&&(overlay||!r.cells.length))legend.append(span('完整方案','ghost'));
  if(r.bounds)legend.append(span('1.2 mm 禁区','blocked'));
  if(!zoom&&r.windows.length)legend.append(span('查询边界','window'));
  const notes=box('line');
  if(mode!==0&&r.cells.length&&base.cells.length){
    const label=el('label'),toggle=el('input');toggle.type='checkbox';toggle.checked=overlay;
    toggle.onchange=()=>{overlay=toggle.checked;redraw()};
    label.append(toggle,span('叠加完整方案'));notes.append(label);
  }
  const note=zoom?(r.cells.length?(r.cells.length===2?'圆点编号对应 TP701、TP702。':'圆点 1 对应 TP701。'):'灰色仅为参考，当前无新增方案。'):
    '查询边长 '+r.windows.map(w=>fmt(w.radius*2)).join(' → ')+' mm，非板框';
  notes.append(span(note,'muted'));
  return box('card canvas',title,diagram(r,base),legend,notes);
}
function story(r,item){
  const panel=box('card',box('line',el('h3','','从查询到提交'),badge(r)));
  if(r.status==='disputed'){
    panel.append(p('两次查询与决策相同，保存的板文件也相同。诊断摘要有差异。本项留在分母中，不计通过或确认失败。','callout warn'),
      box('line',span('MCP 查询'),el('b','',fmt(r.queries)+' / 32 次')),
      box('line',span('搜索用量'),el('b','',fmt(r.steps)+' / 131,072')),
      box('line',span('已提交'),el('b','','是')));return panel;
  }
  const meter=el('progress');meter.max=32;meter.value=r.queries||0;meter.setAttribute('aria-label','MCP 查询预算');
  panel.append(meter);
  const stage=(n,key,value,desc)=>box('stage',span(n,'idx'),box('',box('line',el('b','',key),el('strong','',value)),p(desc)));
  panel.append(stage('01','读取要求与接入点',fmt(r.queries)+' / 32 次',
    '工单 '+amount(r,'brief')+' 次，接点 '+amount(r,'anchors')+' 次，空间窗口 '+amount(r,'window')+' 次。'));
  const windows=r.windows.map((w,i)=>fmt(w.radius*2)+' mm · '+pages(r,i)+' 页');
  panel.append(stage('02','按接点选择窗口',(size(r)/1024).toFixed(1)+' KiB',windows.length?
    '边长 '+windows.join(' → ')+'。右侧为全部查询响应量。':'未取得窗口。'));
  panel.append(stage('03','搜索位置与路径',fmt(r.steps)+' / 131,072',
    '阻值组合 '+fmt(r.pairs)+' 对，直线 '+fmt(r.work.straight)+'、折线 '+fmt(r.work.bent)+'、网格 '+fmt(r.work.grid)+'。'));
  if(r.cells.length){
    const ohm=r.cells[0].resistors.join(' / ')+' kΩ';
    panel.append(stage('04',r.cells.length+' 路监测',mm(r.lead_mm),
      '每路串联 / 对地 '+ohm+'，新增 '+r.vias+' 个过孔。'));
  }else{
    panel.append(stage('04','未提交','—',r.reason==='channel_conflict'?'没有找到可同时放置的双路组合。':
      r.reason==='no_layout'?'搜索未找到可用布局。':'当前阶段未形成候选。'));
  }
  const ph=r.inspection;
  let note='本次没有原生验收记录。';
  if(r.status==='pass')note='原生图板和电气验收通过。';
  if(mode===0&&r.status==='pass')note+='首个测试点用于确定下一组禁布区。';
  if(mode===1&&r.status==='physical_failure')note='隐藏障碍和地铜后，提交方案出现 '+(ph.errors?.drc||0)+' 项 DRC 错误。未进入电气验收。';
  if(mode===2&&item.blocked)note='原方案会侵入禁布区。'+(ph.region!=null?
    '新方案最小净距 '+mm(ph.region)+'。'+(r.status==='pass'?'验收通过。':'未通过。'):
    r.submitted?'方案未通过完整验收。':'求解器未提交，不能计为成功避让。');
  const tone=r.status==='pass'?'':r.submitted?' alert':' warn';
  panel.append(p(note,'callout'+tone));
  return panel;
}
function shift(r,i){
  if(r.status==='disputed')return '争议保留';
  if(!r.cells.length||!r.moves.length)return '—';
  return i===0?'基准':r.moves.map(mm).join(' / ');
}
function findings(item,r){
  const head=el('h2','','同一工单的三种结果');
  const rows=item.attempts.map((a,i)=>[button(modes[i],()=>choose(job,i)),badge(a),
    fmt(a.queries),a.status==='disputed'?'—':(size(a)/1024).toFixed(1)+' KiB',fmt(a.steps),shift(a,i),
    mm(a.lead_mm),fmt(a.vias)]);
  const grid=table(['条件','判定','查询次数','响应量','布局用量','测试点位移','引线长度','过孔'],rows);
  grid.tBodies[0].rows[mode].className='current';
  const panel=$('findings');
  const a=item.attempts[0],note=[];
  if(r.status==='disputed')note.push('结果有争议，不展示本项位移或通过性结论。');
  else if(mode===0)note.push('位移以完整观测的测试点为基准，双路时依次列 TP701 和 TP702。');
  else{
    if(a.queries!==null&&r.queries!==null){
      const d=r.queries-a.queries;
      note.push(d===0?'查询次数与完整观测相同。':'相对完整观测，'+(d>0?'多':'少')+'查 '+Math.abs(d)+' 次。');
    }
    if(mode===1)note.push('接点仍可见，窗口内不提供障碍和地铜。');
    if(mode===2)note.push('禁布区覆盖原 TP701，需同时检查新封装、走线和过孔，净距必须大于 1e−7 mm。');
  }
  panel.replaceChildren(head,box('tablebox',grid),p(note.join(''),'hint'));
  const changes=Object.entries(r.inspection.added||{});
  if(changes.length){
    const chips=box('chips',...changes.map(([key,n])=>span((diagnostics[key]||key)+' × '+n)));
    panel.append(p('相对原板新增的诊断数量，含错误和警告。','hint'),chips);
  }
  if(r.inspection.checks?.protected===false)panel.append(p('原板保护检查也未通过。','hint'));
  if(r.inspection.spice==='confirmed')panel.append(p('独立复核已检查图板、电气阈值及 ngspice 极值读数。','hint'));
}
function ledger(r){
  $('ledger-name').textContent='MCP 查询明细 · '+fmt(r.queries)+' 次';
  if(r.status==='disputed'||!r.calls.length){
    $('calls').replaceChildren(p('不展示未确认的单次查询记录。','hint'));return;
  }
  const rows=r.calls.map((q,n)=>[n+1,q.name,q.name==='window'?fmt(r.windows[q.window].radius*2)+' mm':
      q.name==='anchors'?'通道 '+(1+q.port):'需求',fmt(q.offset),fmt(q.size)]);
  const info='峰值消息帧 '+fmt(r.peak_frame)+' / 32,768 B。响应量为工具返回体字节数，单帧限制单独核验。窗口分多页读取，每一页各计一次查询。';
  $('calls').replaceChildren(table(['序号','工具','目标 / 边长','偏移','返回 B'],rows),p(info,'hint'));
}
function redraw(){
  const item=data.jobs[job],r=item.attempts[mode];
  $('scene').replaceChildren(box('deck',plot(r,item.attempts[0]),story(r,item)));
}
function choose(i,m){
  job=i;mode=m;
  const item=data.jobs[i],r=item.attempts[m];
  [...$('selector').children].forEach((b,n)=>press(b,i===n));
  const controls=item.attempts.map((a,index)=>{
    const b=button('',()=>choose(job,index),m===index);
    b.append(box('line',el('strong','',modes[index]),badge(a)),
      p(fmt(a.queries)+' 次查询 · '+fmt(a.steps)+' 步'),
      span('本组 '+passed(index)+' / '+t.orders+' 通过','muted'));
    return b;
  });
  $('arms').replaceChildren(...controls);
  redraw();findings(item,r);ledger(r);
}
function nav(detail){
  $('detail').hidden=!detail;$('list').hidden=detail;
  press($('detailNav'),detail);press($('listNav'),!detail);
}
function all(){
  const filter=$('filter').value,rows=[];
  data.jobs.forEach((item,i)=>item.attempts.forEach((r,m)=>{
    const k=r.status==='pass'?'pass':r.status==='disputed'?'disputed':r.submitted?'rejected':'empty';
    if(filter!=='all'&&filter!==k)return;
    const jump=button(names[item.key],()=>{choose(i,m);nav(true);$('detailNav').focus()});
    const reason=r.status==='disputed'?'两次诊断不一致':
        r.reason==='channel_conflict'?'双路组合冲突':r.reason==='no_layout'?'未找到布局':
        r.status==='physical_failure'?'DRC 错误 '+r.inspection.errors.drc+' 项':
        r.inspection.region!=null?'禁区净距 '+mm(r.inspection.region):
        r.status==='pass'?'验收通过':r.reason||'—';
    rows.push([jump,modes[m],badge(r),fmt(r.queries),fmt(r.steps),mm(r.lead_mm),fmt(r.vias),reason]);
  }));
  $('matrix').replaceChildren(rows.length?box('tablebox',table(
    ['工单','条件','判定','查询','布局用量','引线','过孔','依据'],rows)):p('无匹配的记录。'));
}
data.jobs.forEach((item,i)=>$('selector').append(button(names[item.key],()=>choose(i,mode))));
$('detailNav').onclick=()=>nav(true);$('listNav').onclick=()=>nav(false);$('filter').onchange=all;
nav(true);choose(0,0);all();
})();
"""
