"""Self-contained Chinese report of the three pinned development calibrations."""

import base64
import json
from hashlib import sha256
from pathlib import Path

from . import archive

_JOBS = ("CTL01-cc", "PWR10-cc", "CTL01-pull", "PWR05-pull")
_TYPES = (
    "participant",
    "alternate",
    "original",
    "open",
    "electrical",
    "short",
    "plane",
    "outage",
    "bill",
    "rule",
    "library",
    "schematic",
)


def _read(folder, name):
    return json.loads((folder / (name + ".json")).read_bytes())


def _phase(summary, a, b):
    differences = []
    for name, one in a["cases"].items():
        two = b["cases"][name]
        x = one.get("physical", {}).get("after", {})
        y = two.get("physical", {}).get("after", {})
        if one != two:
            differences.append(
                dict(
                    case=name,
                    saved=x.get("saved") != y.get("saved"),
                    diagnostics=x.get("diagnostics") != y.get("diagnostics"),
                )
            )
    return dict(totals=summary["totals"], drift=differences)


def _job(key, raw):
    choice = raw["participants"][key]
    record = raw["cases"][key + "/participant"]
    plan = choice["placement"]
    picked = choice["selection"]
    physical = record["physical"]
    electrical = record["analysis"]
    spice = record["spice"]
    # Only the public add-on cell parameters are needed by the diagram.
    cells = [
        {
            field: c[field]
            for field in ("tap", "via", "stub", "bends", "origin", "sign", "series_k", "shunt_k")
        }
        for c in choice["channels"]
    ]
    return dict(
        key=key,
        cells=cells,
        used=plan["used"],
        budget=plan["budget"],
        work=plan["work"],
        choices=[dict(taps=x["taps"], placements=x["placements"]) for x in plan["choices"]],
        pairs=picked["grid_pairs"],
        feasible=picked["feasible"],
        simulations=picked["transient_checks"],
        length=record["receipt"]["size"]["lead_mm"],
        added=physical["preservation"]["added"],
        tests=electrical["counts"],
        gates=electrical["gates"],
        deadline=electrical["fixture"]["deadline_ns"],
        spice=dict(
            count=spice["case_count"],
            errors=spice["max_abs_error"],
            limits=spice["absolute_tolerance_v"],
            status=spice["status"],
        ),
        copper=[
            {k: v[k] for k in ("layer", "net", "xor_mm2", "hausdorff_mm")}
            for v in physical["preservation"]["copper"]
        ],
    )


def _case(name, summaries, raw):
    job, kind = name.split("/")
    result = raw["cases"][name]
    analysis = result.get("analysis", {})
    bad = [dict(gate=g, **analysis["gates"][g]) for g in analysis.get("failed", [])]
    damage = [
        dict(net=v["net"], xor=v["xor_mm2"], distance=v["hausdorff_mm"])
        for v in result.get("physical", {}).get("preservation", {}).get("copper", [])
        if not v["area_ok"] or not v["boundary_ok"]
    ]
    return dict(
        job=job,
        kind=kind,
        bad=bad,
        damage=damage,
        sizes=analysis.get("channels", []),
        states=[s["cases"][name]["status"] for s in summaries],
        controls=[s["controls"].get(name) for s in summaries],
    )


def _payload(folder, final):
    history = [_read(folder.parent / k, "summary") for k in ("v45", "v46")] + [final]
    pairs = [
        (_read(directory, "measurements"), _read(directory, "repeat"))
        for directory in (folder.parent / "v45", folder.parent / "v46", folder)
    ]
    raw = pairs[-1][0]
    left, right = final["observations"]
    contacts = []
    for job in _JOBS:
        name = job + "/open"
        x, y = left[name], right[name]
        if x is None or y is None:
            raise ValueError("incomplete_contact_evidence")
        # Endpoint letters are local to this comparison. No raw UUIDs in the page.
        ids = dict.fromkeys(x["ordered_endpoints"] + y["ordered_endpoints"])
        names = {value: chr(65 + i) for i, value in enumerate(ids)}
        endpoints = ["–".join(names[part] for part in row["ordered_endpoints"]) for row in (x, y)]
        contacts.append(
            dict(
                job=job,
                first=x["digest"][:12],
                second=y["digest"][:12],
                same=x == y,
                possible=x["possible"],
                endpoints=endpoints,
            )
        )
    return dict(
        phases=[_phase(s, *ab) for s, ab in zip(history, pairs, strict=True)],
        contacts=contacts,
        protocol=final["protocol"][:16],
        jobs=[_job(k, raw) for k in _JOBS],
        cases=[
            _case(k + "/" + t, history, raw)
            for k in _JOBS
            for t in _TYPES
            if k + "/" + t in final["cases"]
        ],
    )


def _hash(text):
    return base64.b64encode(sha256(text.encode()).digest()).decode()


def _document(data):
    raw = json.dumps(
        data, ensure_ascii=True, separators=(",", ":"), sort_keys=True, allow_nan=False
    )
    raw = raw.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    csp = (
        "default-src 'none'; base-uri 'none'; form-action 'none'; "
        f"script-src 'sha256-{_hash(_JS)}'; style-src 'sha256-{_hash(_CSS)}'"
    )
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{csp}">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        "<title>CopperLoop · 跨板监测支路评测</title>"
        f"<style>{_CSS}</style></head><body>{_HTML}"
        f'<script id="evidence" type="application/json">{raw}</script>'
        f"<script>{_JS}</script></body></html>\n"
    )


def render(folder: Path, out: Path):
    """Verify v47 including both predecessors. An existing destination is never replaced."""
    validated = archive.load(folder)
    html = _document(_payload(folder, validated))
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8", newline="\n") as handle:
        handle.write(html)


_HTML = """
<header><div class="top wrap"><div class="brand">
<svg viewBox="0 0 36 36" width="34" height="34" aria-hidden="true"><rect fill="#183d39" width="36" height="36" rx="9"/>
<g fill="none" stroke="#f3c07b" stroke-width="2.3"><path d="M25 10H13l-5 5v7l5 5h12M23 18h-8"/><circle cx="25" cy="10" r="2.2"/><circle cx="25" cy="27" r="2.2"/></g></svg>
CopperLoop <span>1.6.0</span></div><div class="verified"><i></i>归档已复核</div></div></header>
<main class="wrap">
<section class="intro">
<div><p class="over">工程验证 &nbsp; / &nbsp; 开发集</p>
<h1>跨板监测支路评测</h1>
<p>在三块开发板上增设监测端口，核对原电路、布线和负载下的电气表现。</p></div>
<div id="summary" class="metrics"></div>
</section>
<nav aria-label="报告视图">
<button data-view="design">工单与指标</button>
<button data-view="history">三轮校准</button>
<button data-view="cases">判断明细 <small>27</small></button>
</nav>
<section id="design">
<div class="jobs" id="orders" aria-label="工单选择"></div>
<div id="panel"></div>
</section>
<section id="history" hidden>
<div class="title"><div><h2>同一组工单，三次复验</h2><p>每轮独立执行两次。两份记录存在争议时，该项保留为未决。</p></div></div>
<div class="stages" id="stages" aria-label="选择校准轮次"></div><div id="history-body"></div>
</section>
<section id="cases" hidden>
<div class="title"><div><h2>逐项查看判定依据</h2>
<p>4 项确定性求解器交付与 23 项对照。负例被按预期拦截，也计为对照符合。</p></div></div>
<div class="toolbar"><label>工单<select id="job-filter" aria-label="筛选工单"></select></label>
<label>类型<select id="kind-filter" aria-label="筛选判断类型">
<option value="all">全部判断</option><option value="solver">求解器交付</option>
<option value="control">校准对照</option><option value="dispute">曾有争议</option>
<option value="changed">判定曾变化</option><option value="unresolved">本轮未决</option>
</select></label><span id="shown" aria-live="polite"></span></div>
<div id="matrix"></div>
</section>
<footer><span>仅限开发集 · 确定性求解器 · 无模型调用或留出产品</span>
<span id="protocol"></span></footer>
<noscript>此离线报告需要浏览器启用 JavaScript 才能切换工单和查看证据。</noscript>
</main>
"""

_CSS = """
:root{--ink:#1a312f;--muted:#586d69;--paper:#f4f6f3;--stroke:#d6dfd9;--jade:#096d5d;--mint:#e5f3ec;--copper:#986120;--mono:ui-monospace,"SFMono-Regular",Consolas,monospace}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:14px/1.65 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
[hidden]{display:none!important}h1,h2,h3,h4,p{margin:0}p{color:var(--muted)}h1{font-size:clamp(27px,3.2vw,42px);font-weight:680;line-height:1.3;letter-spacing:-.03em;margin:5px 0 9px}h2{font-size:22px;letter-spacing:-.02em;line-height:1.45}h3{font-size:17px;line-height:1.5}h4{font-size:14px}
.wrap{width:min(1180px,92%);margin:auto}header{background:#fff;border-bottom:1px solid var(--stroke)}.top,.intro,.brand,.verified,nav,.title,footer,.toolbar,.legend,.row,.chipset{display:flex;align-items:center;gap:12px}.top,.intro,.title,footer,.row{justify-content:space-between}
.top{height:66px}.brand{font-size:21px;font-weight:750;letter-spacing:-.04em;gap:9px}.brand span,.tag{font:12px var(--mono);letter-spacing:0;color:var(--muted);border:1px solid var(--stroke);padding:4px 6px;border-radius:5px}
.verified{color:var(--jade);font-size:13px;gap:7px}.verified i{height:7px;width:7px;border-radius:50%;background:#15916a;box-shadow:0 0 0 4px var(--mint)}
.intro{padding:34px 0 26px}.over{font-size:12px;letter-spacing:.12em;color:var(--jade);font-weight:650}
.metrics{display:flex;align-items:center;gap:24px}.metric{min-width:90px;border-left:1px solid var(--stroke);padding-left:22px}.metric b{display:block;font:600 29px/1.5 var(--mono);letter-spacing:-.05em}.metric small{font-size:12px;color:var(--muted)}
button,select,summary{cursor:pointer;color:inherit;font:inherit}button{background:none;border:none;padding:0;text-align:left}button:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #cd8538;outline-offset:3px}button:hover{color:var(--jade)}nav{gap:30px;border-bottom:1px solid var(--stroke);margin-bottom:22px}
nav button{padding:10px 0;border-bottom:3px solid transparent;color:var(--muted);font-size:15px;font-weight:600;margin-bottom:-1px}nav button[aria-pressed=true]{color:var(--jade);border-color:var(--jade)}nav small{font:11px var(--mono);border-radius:5px;padding:3px 5px;background:#dfe8e3}
.jobs,.stages{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:16px}
.jobs button,.stages button,.card,details,.tablebox{background:white;border:1px solid var(--stroke);border-radius:13px;min-width:0}
.jobs button,.stages button{padding:13px 17px}.jobs button:hover,.stages button:hover{border-color:#79ab98}
.jobs button[aria-pressed=true],.stages button[aria-pressed=true]{background:#e9f4ee;box-shadow:inset 0 0 0 1px var(--jade);border-color:var(--jade)}
.jobs b{font:650 15px var(--mono);display:block;margin-bottom:5px}.jobs span{display:block;font-size:13px}.jobs button[aria-pressed=true] b{color:var(--jade)}
.layout{display:grid;grid-template-columns:1.15fr 1fr;gap:16px}.card,.tablebox,details{overflow:hidden}.card{padding:22px}.plot{background:#112e2b;color:#e9f8ef;border-color:#173d38;display:flex;flex-direction:column;position:relative}.plot p,.plot small{color:#b7cec6}.plot h3{font-size:16px}.plot .tag{color:#bfd5cb;border-color:#4b6d67}
.board{display:flex;flex:1;min-height:260px;background:radial-gradient(#36615b 0.7px,transparent .9px) 0 0/15px 15px;border:1px solid #34554f;border-radius:9px;margin:16px 0 12px;position:relative}
.board svg{position:absolute;inset:0;width:100%;height:100%}.legend{color:#b7cec6;font-size:12px;gap:18px;flex-wrap:wrap}.legend span:before{content:"";display:inline-block;vertical-align:middle;background:#79dec3;width:16px;height:3px;margin-right:6px}.legend span:nth-child(2):before{background:none;border-top:2px dashed #e7a963}.legend span:nth-child(3):before{background:#edb476;width:9px;height:9px;border-radius:50%}
.label{font-size:12px;color:var(--muted)}.good,.warn,.bad,.quiet,.elec{display:inline-block;white-space:nowrap;font-size:12px;padding:2px 8px;border-radius:5px;font-weight:550}
.good{color:#065d48;background:#def3e9}.warn{color:#905712;background:#fff0d7}.bad{color:#993e2f;background:#fae7e1}.quiet{color:#4f605d;background:#e9efeb}.elec{color:#4a578b;background:#eff0fc}
.values,.stats{display:grid;grid-template-columns:repeat(2,1fr);gap:12px;margin:15px 0}
.values>div{background:#f2f6f3;padding:12px 14px;border-radius:9px}.values b{display:block;font-size:24px;line-height:1.35;font-weight:650}.values .label{display:block}
.stats{grid-template-columns:repeat(3,1fr);border-bottom:1px solid var(--stroke);padding-bottom:13px}.stats b{font:600 17px/1.5 var(--mono);display:block}
.search{font-size:13px;margin-top:14px}.search .row{margin-top:10px}.search b{font:600 13px var(--mono)}
progress{display:block;width:100%;height:7px;border:none;border-radius:10px;overflow:hidden;background:#e9efeb;accent-color:var(--jade);margin:6px 0 8px}
progress::-webkit-progress-bar{background:#e9efeb}progress::-webkit-progress-value{background:var(--jade);border-radius:10px}progress::-moz-progress-bar{background:var(--jade)}
.notes{font-size:12px;color:var(--muted);line-height:1.8}.stamp{display:block;color:#73938b;font:11px var(--mono);overflow-wrap:anywhere}
.metrics-box{margin:16px 0;padding:18px 22px}.readings{display:grid;grid-template-columns:repeat(4,1fr);gap:20px;margin:15px 0}.readings b{display:block;font:600 19px/1.6 var(--mono);letter-spacing:-.04em}.readings>div+div{border-left:1px solid var(--stroke);padding-left:18px}
details{margin-top:12px}summary{font-weight:600;padding:16px 20px}summary:hover{background:#f7faf8}details[open] summary{border-bottom:1px solid var(--stroke)}
table{width:100%;border-collapse:collapse;text-align:left;font-size:13px}th,td{padding:12px 15px;border-bottom:1px solid #e7eee9;vertical-align:middle}th{font-weight:550;color:var(--muted);background:#f8faf8;font-size:12px}tr:last-child td{border:none}tr:hover td{background:#f8fbf9}
code,.mono{font:12px/1.5 var(--mono);overflow-wrap:anywhere}details .notes{padding:14px 18px;border-top:1px solid var(--stroke)}
.title{margin:24px 0 16px}.title p{margin-top:5px}.stages{grid-template-columns:repeat(3,1fr)}.stages button{padding:17px}.stages b{font-size:18px;display:block;margin:8px 0 4px}.stages strong{font:600 23px var(--mono);margin-right:6px}.stages p{font-size:13px}
.context{margin:16px 0;padding:16px 20px;background:#faf1e3;border-left:3px solid #c18743;color:#6a4b25;border-radius:0 8px 8px 0}
.toolbar{justify-content:flex-start;flex-wrap:wrap;margin-bottom:15px}.toolbar label{font-size:13px;color:var(--muted);display:flex;align-items:center;gap:8px}select{background:white;color:var(--ink);border:1px solid #ccd8d1;padding:7px 10px;border-radius:7px}#shown{margin-left:auto;color:var(--muted);font-size:13px}
.matrix td:first-child{font-weight:600}.matrix td:last-child{min-width:160px;max-width:300px}.matrix td small{display:block;color:var(--muted);font-size:12px}.matrix .code{font:12px var(--mono)}
footer{border-top:1px solid var(--stroke);margin-top:26px;padding:19px 0 32px;color:var(--muted);font-size:12px;flex-wrap:wrap}
@media(max-width:940px){
.intro{align-items:flex-start;flex-direction:column;gap:18px}.metric:first-child{border:0;padding-left:0}.layout{grid-template-columns:1fr 1fr}.card{padding:17px}.readings{gap:10px}.readings b{font-size:16px}
.jobs button{padding:12px}.stages b{font-size:16px}th,td{padding:10px 8px}.matrix td:last-child{min-width:130px}
}
@media(max-width:790px){
.layout{grid-template-columns:1fr}.plot{min-height:374px}.jobs{grid-template-columns:1fr 1fr;gap:8px}.jobs button{display:flex;align-items:center;justify-content:space-between;gap:7px;flex-wrap:wrap}.jobs b{margin:0}
.stages{gap:7px}.stages button{padding:10px}.stages .row{flex-wrap:wrap;gap:6px}.stages strong{font-size:18px}.stages b{font-size:14px}.stages p{font-size:12px}
.readings{grid-template-columns:1fr 1fr;gap:16px}.readings>div:nth-child(odd){border:0;padding-left:0}.matrix table,.matrix tbody,.matrix td,.matrix tr{display:block}.matrix thead{display:none}.matrix tr{padding:12px 15px;border-bottom:1px solid var(--stroke)}.matrix td{display:flex;justify-content:space-between;align-items:center;gap:12px;min-height:32px;border:0;padding:4px 0;max-width:none!important;flex-wrap:wrap}.matrix td:before{content:attr(data-label);color:var(--muted);font-size:12px;font-weight:400}.matrix td small{display:inline-block}
}
@media(max-width:595px){
.wrap{width:92%}.top{height:56px}.brand{font-size:18px}.brand svg{width:29px}.intro{padding:20px 0 13px}.intro p:last-child{font-size:13px}.metrics{gap:5vw}.metric{padding-left:5vw;min-width:0}.metric b{font-size:22px}.metric small{font-size:11px}
nav{justify-content:space-between;gap:4px;margin-bottom:15px}nav button{font-size:14px}
.jobs button{display:block}.jobs span{font-size:12px}.jobs b{margin-bottom:3px}
.row{flex-wrap:wrap;gap:6px}.readings b{font-size:15px}.readings .label{font-size:11px}.values b{font-size:21px}.stats b{font-size:15px}.card{padding:14px}
.plot{min-height:330px}.board{min-height:215px}.plot h3{font-size:15px}.legend{gap:12px}.stages{grid-template-columns:1fr}.stages button{display:grid;grid-template-columns:1fr 1fr;column-gap:10px}.stages b{margin:0}.stages p{grid-column:span 2}.title h2{font-size:20px}
table{font-size:12px}th,td{padding:10px 5px;overflow-wrap:anywhere}.grid-table{table-layout:fixed}.grid-table td:first-child{font-weight:500}.toolbar{gap:8px}.toolbar label{display:grid;flex:1}select{max-width:100%;padding:7px 5px}#shown{display:block;width:100%}.stats{gap:8px}
}
"""

_JS = r"""
'use strict';
const D=JSON.parse(document.getElementById('evidence').textContent), T=D.phases[2].totals;
const $=id=>document.getElementById(id);
function elem(t,cls='',txt=null){
  const e=document.createElement(t);if(cls)e.className=cls;if(txt!==null)e.textContent=txt;return e;
}
function box(cls,...children){const d=elem('div',cls);d.append(...children);return d}
const text=(s,c='')=>elem('span',c,s), p=(s,c='')=>elem('p',c,s);
const fmt=n=>n.toLocaleString('en-US'), pct=(v,n=2)=>(100*v).toFixed(n)+'%', sci=n=>n===0?'0':n.toExponential(3);
function press(node,current){node.setAttribute('aria-pressed',String(current))}
function table(headers,rows,klass=''){
  const t=elem('table',klass),row=t.createTHead().insertRow();
  for(const h of headers){const th=elem('th','',h);th.scope='col';row.append(th)}
  const body=t.createTBody();
  for(const data of rows){const r=body.insertRow();data.forEach((value,i)=>{
    const td=r.insertCell();td.dataset.label=headers[i];td.append(value instanceof Node?value:document.createTextNode(String(value)));
  })}
  return t;
}
function details(label,content,note){
  const e=elem('details');e.append(elem('summary','',label),content,p(note,'notes'));return e;
}
const jobs={'CTL01-cc':'双路 CC 监测','PWR10-cc':'双路 CC 监测','CTL01-pull':'GPIO9 上拉监测','PWR05-pull':'SCL 上拉监测'};
const name=k=>k.split('-')[0]+' · '+jobs[k];
const kinds={participant:'求解器交付',alternate:'另一组可行值',original:'原板未修改',open:'人为断线',electrical:'跨通道失配',short:'短路退化',plane:'电源铜区受损',outage:'仿真器缺失',bill:'BOM 错配',rule:'修改设计规则',library:'额外库编辑',schematic:'额外原理图编辑'};
const statuses={pass:['通过','good'],invalid_delivery:['交付无效','quiet'],unresolved:['未决','warn'],physical_failure:['物理失败','bad'],electrical_failure:['电气失败','elec']};
const status=k=>text(...statuses[k]);
const title=(heading,tag)=>box('row',elem('h3','',heading),tag);
const stat=(k,v)=>box('',text(k,'label'),elem('b','',v));
const pair=(a,b)=>box('row',text(a),elem('b','',b));
function meter(k,v,total){
  const e=elem('progress');e.max=total;e.value=v;e.setAttribute('aria-label',k);
  return box('search',pair(k,fmt(v)+' / '+fmt(total)),e);
}
for(const [k,v] of [['工单通过',T.participant_pass+'/'+T.orders],['对照符合',T.validated_controls+'/'+T.controls],['对照字节一致',T.strict_controls+'/'+T.controls]]){
  $('summary').append(box('metric',elem('small','',k),elem('b','',v)));
}
$('protocol').textContent='KiCad 10.0.8  ·  ngspice 44.2  ·  '+D.protocol;
const nav=[...document.querySelectorAll('nav button')];
function view(target){
  nav.forEach(b=>{const on=b.dataset.view===target;press(b,on);$(b.dataset.view).hidden=!on});
}
nav.forEach(b=>b.onclick=()=>view(b.dataset.view));

function preview(cells){
  const svg=document.createElementNS('http://www.w3.org/2000/svg','svg');
  svg.setAttribute('role','img');svg.setAttribute('aria-label','新增监测支路的局部走线与电阻位置');
  const pts=[];
  function shape(tag,attrs,txt=null){
    const e=document.createElementNS(svg.namespaceURI,tag);
    for(const [k,v] of Object.entries(attrs))e.setAttribute(k,v);
    if(txt!==null)e.textContent=txt;
    svg.append(e);
  }
  function dot(pt,r,fill){pts.push(pt);shape('circle',{cx:pt[0],cy:pt[1],r,fill})}
  function wire(path,top=false){
    pts.push(...path);
    const attrs={points:path.map(p=>p.join(',')).join(' '),fill:'none','stroke-linecap':'round','stroke-linejoin':'round'};
    shape('polyline',{...attrs,stroke:'#081f1c','stroke-width':.35});
    shape('polyline',{...attrs,stroke:top?'#efac68':'#6de4c3','stroke-width':.2,'stroke-dasharray':top?'.3 .2':'none'});
  }
  function label([x,y],s,size,angle=0,color='#162f29'){
    shape('text',{x,y,'font-size':size,'font-weight':650,fill:color,'font-family':'monospace','text-anchor':'middle','dominant-baseline':'central',transform:'rotate('+angle+' '+x+' '+y+')'},s);
  }
  const copper='#f6be76';
  cells.forEach((c,i)=>{
    const [x0,y0,angle]=c.origin,a=angle*Math.PI/180;
    const at=(u,v)=>[x0+u*Math.cos(a)+v*c.sign*Math.sin(a),y0-u*Math.sin(a)+v*c.sign*Math.cos(a)];
    const axis=angle%180===90?-90:0;
    if(c.stub){wire([c.stub,c.tap],true);dot(c.stub,.16,'#efac68')}
    wire([c.tap,...c.bends,at(0,0)]);
    wire([at(1.65,0),at(1.65,2)]);
    wire([at(1.65,1),at(3.9,1)]);
    for(const [y,val] of [[0,c.series_k],[2,c.shunt_k]]){
      const [cx,cy]=at(.825,y);
      const rect=(dx,w,h,color,border)=>shape('rect',{x:cx+dx-w/2,y:cy-h/2,width:w,height:h,rx:.08,fill:color,stroke:border,'stroke-width':.04,transform:'rotate('+axis+' '+cx+' '+cy+')'});
      rect(-.825,.8,.95,copper,'#e6a05a');rect(.825,.8,.95,copper,'#e6a05a');
      rect(0,1.26,.74,'#184d46','#8cd9ba');
      label([cx,cy],val+'k',.30,axis,'#f6f9f0');
      pts.push(at(0,y),at(1.65,y));
    }
    dot(c.tap,.30,c.via?copper:'#74d4bd');if(c.via)dot(c.tap,.135,'#132d2a');
    dot(at(3.9,1),.75,copper);dot(at(3.9,1),.56,'#f8d8a3');
    label(at(3.9,1),'TP'+(701+i),.32);
    label(at(0,2),'G',.32);
  });
  const xs=pts.map(p=>p[0]),ys=pts.map(p=>p[1]);
  const l=Math.min(...xs),r=Math.max(...xs),t=Math.min(...ys),b=Math.max(...ys);
  svg.setAttribute('viewBox',[l-1.35,t-1.35,r-l+2.7,b-t+2.7].join(' '));
  return box('board',svg);
}

const tests={high_min:'高态比下限',high_max:'高态比上限',low:'低态电压',separation:'最小摆幅',loading:'负载损失',open:'开路损失',short:'短路损失',short_bound:'短路损失上界',legacy:'原线阶跃残差',settling:'端口阶跃残差',spread:'跨通道极差'};
const unit=(k,v)=>['low','separation'].includes(k)?(v*1000).toFixed(2)+' mV':pct(v,3);
function design(index){
  const j=D.jobs[index], dual=j.cells.length===2, c=j.cells[0];
  [...$('orders').children].forEach((n,i)=>press(n,i===index));
  const plot=box('plot card',title(name(j.key),text('局部示意','tag')),preview(j.cells),
    box('legend',text('背面铜线'),text('正面铜线'),text('焊盘与过孔')),
    p('仅显示新增支路。G 为接地焊盘，TP 为测试点。','notes'));
  const s=box('card',title('元件与布局',status(D.cases.find(x=>x.job===j.key&&x.kind==='participant').states[2])),
    box('values',stat(dual?'每路串联电阻':'串联电阻',c.series_k+' kΩ'),stat(dual?'每路对地电阻':'对地电阻',c.shunt_k+' kΩ')),
    box('stats',stat('引线总长',j.length.toFixed(3)+' mm'),stat('新增线段',j.added.segment+' 段'),stat('新增过孔',(j.added.via||0)+' 个')),
    meter('阻值组合可行数',j.feasible,j.pairs),p('求解器共检查 '+fmt(j.simulations)+' 个瞬态角点，布置 '+j.added.footprint+' 个新封装。','notes'),
    meter('布局搜索用量',j.used,j.budget),
    p(j.choices.map((x,i)=>'通道 '+(i+1)+' 有 '+x.taps+' 个接入点、'+x.placements+' 个候选位置').join('；')+'。','notes'));
  const gate=k=>j.gates['ch0.'+k].value;
  const nominal=box('card metrics-box',title('独立电气验收',text(j.spice.count+' 个极值工况交叉复验','good')),
    box('readings',stat('高态读数比',pct(gate('high_min'),1)+' – '+pct(gate('high_max'),1)),
    stat('最小摆幅',unit('separation',gate('separation'))),
    stat('短路损失上界',pct(gate('short_bound'))),stat('端口残差 · '+j.deadline/1000+' µs',pct(gate('settling'),3))),
    p('1 V 假设夹具。每路测 '+j.tests[0].loaded+' 个双向阶跃、'+j.tests[0].open+' 个开路及 '+j.tests[0].short+' 个短路稳态。'+(dual?'两路采用相同阻值，单路结果相同。':'')+'电气模型不覆盖芯片、总线合规或实物可靠性。','notes'));
  const gateRows=[];
  for(const [key,v] of Object.entries(j.gates)){
    const [ch,k]=key.split('.');
    gateRows.push([text((ch==='cc'?'双路':ch==='ch0'?'①':'②')+' '+tests[k]),unit(k,v.value),(v.op==='>='?'≥ ':'≤ ')+unit(k,v.limit),unit(k,v.margin),v.cases.join(' + ')]);
  }
  const gates=details('判据、裕量与最差角点 · '+gateRows.length+' 项',
    table(['判据','最差值','限值','裕量','角点编号'],gateRows,'grid-table'),
    '正裕量代表满足该项要求。跨通道极差由两端高态读数比计算。CC 零激励下的短路损失上界仅为解析约束。');
  const phases={legacy_v:'原线阶跃',deadline_v:'端口阶跃',line_v:'原线稳态',pad_v:'端口稳态'};
  const spice=details('ngspice 电压复验 · '+(j.spice.status==='confirmed'?'误差在限内':'待确认'),
    table(['测量','最大绝对误差','允许误差'],Object.entries(j.spice.errors).map(([k,v])=>[phases[k],sci(v)+' V',sci(j.spice.limits[k])+' V']),'grid-table'),
    '独立复验核对极值工况的电压读数。模拟器与计算值吻合，仍须另行判定技术指标。');
  const tasks={bent:'折线',grid:'网格',joint:'联合筛选',straight:'直线',taps:'接入点'};
  const search=details('布局搜索分项 · '+fmt(j.used)+' 次',table(['阶段','搜索用量'],Object.entries(j.work).map(([k,v])=>[tasks[k],fmt(v)])),
    '各阶段计数合并为预算用量。引线总长不含单元内部走线和过孔垂直长度。');
  $('panel').replaceChildren(box('layout',plot,s),nominal,gates,spice,search);
  if(j.copper.length)$('panel').append(details('原有非地铜区 · '+j.copper.length+' 组',
    table(['网络','铜层','对称差 mm²','边界偏移 mm'],j.copper.map(x=>[x.net,x.layer,sci(x.xor_mm2),sci(x.hausdorff_mm)]),'grid-table'),
    '同层同网络的填充区域须保持拓扑，对称差不超过 1e−8 mm²，边界偏移不超过 1e−7 mm。'));
}
D.jobs.forEach((j,i)=>{
  const b=elem('button');b.append(elem('b','',j.key.split('-')[0]),text(jobs[j.key]));b.onclick=()=>design(i);$('orders').append(b);
});
const stages=['保存摘要有差异','断线诊断仍有分歧','按接点核验证据'];
const version=i=>'v'+(45+i);
function historyPanel(index){
  [...$('stages').children].forEach((el,i)=>press(el,index===i));
  const frame=D.phases[index],t=frame.totals;
  const changes=frame.drift.filter(x=>x.diagnostics).map(x=>name(x.case.split('/')[0]));
  const saved=frame.drift.filter(x=>x.saved).length;
  const panel=$('history-body');
  const intro=[
    '两次回放中有 '+saved+' 个已保存板文件的摘要不同。即使各自显示通过，也不能据此确认交付。原始争议保留为未决。',
    '保存板摘要已一致。已有的单项断线规则未能解释全部差异，仍有 '+changes.length+' 项断线对照未通过复核。此前的争议记录没有改写。',
    '同一条断线可以由多个相接物体表示。仅当保存板相同、恰有一处未连接、其余物理检查满足要求，且诊断落在该板预先登记的接点集合内，才接受两份证据等价。'
  ];
  const body=box('card',title(stages[index],text(t.calibrated?'校准通过':'未完成校准',t.calibrated?'good':'warn')),
    p(intro[index],'context'),box('readings',
      stat('求解器交付通过',t.participant_pass+' / '+t.orders),
      stat('对照符合预期',t.validated_controls+' / '+t.controls),
      stat('全部未决',(t.statuses.unresolved||0)+' 项'),
      stat('严格字节一致',t.identical?'是':'否')));
  panel.replaceChildren(body);
  if(index===2){
    const statbox=box('title',box('',elem('h2','','逐板检查断线证据'),
      p('按完整记录严格比较，有 '+t.strict_controls+' 项对照符合。仅归一化 '+t.changed_witnesses+' 处已登记的接点差异后，共 '+t.validated_controls+' 项符合。')));
    const contactRows=D.contacts.map(c=>[name(c.job),text(c.first,'mono'),text(c.second,'mono'),c.endpoints.join(' → '),c.possible,text(c.same?'原始一致':'接点等价',c.same?'good':'warn')]);
    panel.append(statbox,box('tablebox matrix',table(['工单','首次诊断摘要','重复诊断摘要','端对象对','允许的组合','复核结果'],contactRows)),
      p('仅展示诊断摘要前 12 位。每行用独立字母标记端点对象，箭头表示两次回放。归一化仅用于比较，原始记录保留，断线仍判物理失败。','context'));
  }else{
    body.append(p(changes.length?'诊断摘要出现差异的工单包括 '+changes.join('、')+'。':'本轮未发现诊断摘要差异。'));
  }
  const lines=Object.entries(t.statuses).map(([k,v])=>[status(k),v]);
  panel.append(details('本轮各状态数量',table(['判定','项数'],lines),
    '未决既可能来自证据冲突，也可能是刻意移除仿真器的故障注入，二者在判断明细中分列。'));
}
D.phases.forEach((x,i)=>{
  const t=x.totals,b=elem('button');b.append(box('row',text(version(i),'tag'),text(t.calibrated?'已校准':'保留失败',t.calibrated?'good':'warn')),
    elem('b','',stages[i]),p(''));
  b.lastChild.append(elem('strong','',t.validated_controls+' / '+t.controls),text('对照符合'));
  b.onclick=()=>historyPanel(i);$('stages').append(b);
});
function cause(r){
  if(r.damage.length)return r.damage[0].net+' 对称差 '+r.damage[0].xor.toFixed(6)+' mm²';
  if(r.bad.length){
    const g=r.bad[0],k=g.gate.split('.')[1];
    return tests[k]+' '+unit(k,g.value)+' > '+unit(k,g.limit);
  }
  if(r.kind==='open')return '检出一处断线，接点证据已核对';
  if(r.kind==='participant'||r.kind==='alternate')return '串联 / 对地 '+r.sizes[0].series_k+' / '+r.sizes[0].shunt_k+' kΩ';
  return {bill:'物料清单与交付不一致',original:'未新增监测支路',rule:'原设计规则被改写',library:'交付范围外的库改动',schematic:'交付范围外的原理图改动',outage:'模拟 ngspice 缺失，按预期未决'}[r.kind];
}
function matrix(){
  const f=$('job-filter').value,k=$('kind-filter').value;
  const results=D.cases.filter(row=>{
    if(f!=='all'&&row.job!==f)return false;
    const main=row.kind==='participant';
    return k==='all'||(k==='solver'&&main)||(k==='control'&&!main)||
      (k==='dispute'&&D.phases.some(x=>x.drift.some(d=>d.case===row.job+'/'+row.kind)))||
      (k==='changed'&&new Set(row.states).size>1)||(k==='unresolved'&&row.states[2]==='unresolved');
  });
  $('shown').textContent=results.length+' / '+D.cases.length+' 项';
  if(!results.length){$('matrix').replaceChildren(p('当前组合没有符合条件的记录。','context'));return}
  const rows=results.map(r=>{
    const type=r.kind==='electrical'&&r.job.endsWith('pull')?'端口稳定过慢':kinds[r.kind];
    const decision=r.controls[2]===null?'求解器交付':r.controls[2]?'对照符合':'对照不符';
    return [box('',text(r.job.split('-')[0],'code'),elem('small','',jobs[r.job])),type,...r.states.map(status),box('',text(cause(r)),elem('small','',decision))];
  });
  $('matrix').replaceChildren(box('tablebox matrix',table(['工单','交付 / 对照','v45','v46','v47','v47 判据'],rows)),
    p('未决不计通过。v47 的仿真器缺失属于故障注入，按预期未决。','context'));
}
$('job-filter').add(new Option('全部工单','all'));
D.jobs.forEach(j=>$('job-filter').add(new Option(name(j.key),j.key)));
$('job-filter').onchange=matrix;$('kind-filter').onchange=matrix;
view('design');design(0);historyPanel(2);matrix();
"""
