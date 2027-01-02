"""Self-contained replay of a decision and the evidence available at that point."""

import json

from ..transferlab.contract import need


def render(report, record):
    need(report["totals"]["calibrated"], "uncalibrated")
    data = dict(
        rows=report["rows"],
        totals=report["totals"]["arms"],
        worlds=report["worlds"],
        plans={k: v["design"] for k, v in record["setup"]["parts"].items() if k != "common"},
        native={
            k: {
                tag: [m for m, x in r["model"]["checks"].items() if not x]
                for tag, r in b["responses"].items()
            }
            for k, b in record["grades"].items()
        },
        designs={
            tag: code
            for entry in record["drafts"].values()
            for tag, code in entry["stations"].items()
        },
    )
    payload = json.dumps(data, ensure_ascii=True, allow_nan=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    return PAGE.replace("$$DATA$$", payload)


PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>CopperLoop · 两次查询能决定发哪一版吗？</title>
<style>
:root{color-scheme:light;--ink:#15283c;--blue:#164385;--ok:#056554;--alert:#9b4a10;--dim:#4f647c;--line:#d5dee7;--bg:#f3f6f9}
*{box-sizing:border-box}body{margin:0 auto;background:var(--bg);color:var(--ink);font:15px/1.65 system-ui,sans-serif;
max-width:1150px;padding:20px clamp(12px,4vw,42px) 48px;font-variant-numeric:tabular-nums}
header,.line,nav,.kpis{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
header{padding-bottom:14px;border-bottom:1px solid var(--line);color:var(--dim);font-size:13px}
header b{font-size:20px;letter-spacing:-.6px;color:var(--blue)}
h1,h2,h3,p{margin:0}h1{margin:30px 0 8px;font-size:clamp(25px,3.6vw,40px);line-height:1.25;letter-spacing:-.03em}
h2{font-size:20px}h3{font-size:15px}p{color:var(--dim)}.intro{margin-bottom:20px}
.kpis{gap:1px;background:#456182;border-radius:12px;overflow:hidden;align-items:stretch}
.kpis div{flex:1;padding:16px 24px;background:#133455;color:#e1effc;display:grid;gap:1px}
.kpis b{font-size:30px;color:white;line-height:1.4}.kpis small{font-size:13px}
main{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.3fr);gap:16px;margin:16px 0}
section{background:white;padding:22px;border:1px solid var(--line);border-radius:12px;min-width:0}
#arms{margin:16px 0}.matrix{display:grid;grid-template-columns:minmax(100px,1.7fr) 1fr 1fr .7fr;align-items:center;gap:5px}
.matrix span:not(:first-child){text-align:center}.label{color:var(--dim);font-size:12px;padding:0 10px 5px}
button{font:inherit;font-weight:600;cursor:pointer;border-radius:6px;border:1px solid var(--line);background:white;
color:var(--ink);min-height:38px}button:hover{border-color:var(--blue)}button:focus-visible{outline:3px solid #139cc3;outline-offset:2px}
button[aria-pressed=true]{color:white;background:var(--blue);border-color:var(--blue)}
button.matrix{font-size:14px;text-align:left;font-weight:540;padding:11px 10px;margin-bottom:5px;width:100%}
.muted,small{font-size:13px;color:var(--dim)}.kpis small{color:#c4dbec}
nav{margin:14px 0 6px;display:grid;grid-template-columns:repeat(8,1fr);gap:4px}nav button{font-size:13px;padding:6px 2px}
.pill{font-size:13px;background:#e7f6ef;color:var(--ok);font-weight:680;padding:4px 11px;border-radius:4px}
.bad{background:#fff0dd;color:var(--alert)}#status{margin:20px 0 7px}
#facts{min-height:105px}#facts div{display:flex;justify-content:space-between;gap:12px;align-items:center;
padding:8px 0;border-bottom:1px solid var(--line);font-size:14px}#facts div:first-child{border-top:1px solid var(--line)}
#facts span{color:var(--dim)}.reason{line-height:1.6;font-size:14px}#facts .missing{color:var(--alert)}#decision{font-size:19px}
details{font-size:14px;margin:12px 0}summary{color:var(--blue);cursor:pointer;font-weight:650}
details p{margin:7px 0 0}.slots{display:grid;grid-template-columns:1fr 1fr;gap:14px;margin:15px 0}
.station{background:#f4f7fa;padding:16px;border-radius:9px;border:1px solid transparent}
.station.in{border-color:#3e897c;background:#f1f9f6}.station b{display:block;font-size:17px;margin:5px 0 8px}
.parts{display:grid;grid-template-columns:repeat(4,1fr);gap:6px;margin-bottom:10px}.parts div{background:white;border:1px solid var(--line);text-align:center;padding:3px;border-radius:5px}
.parts small{display:block;font-size:12px}footer{font-size:13px;color:var(--dim);padding:18px 0}
@media(max-width:875px){main{grid-template-columns:1fr}.kpis div{padding:13px}.kpis small{font-size:12px}
#facts{min-height:0}.slots{grid-template-columns:1fr}}
@media(max-width:530px){.kpis div{flex-basis:100%;display:flex;gap:10px;align-items:center;justify-content:space-between;padding:10px 13px}
.kpis b{font-size:21px}.kpis small{display:none}section{padding:14px}header{font-size:12px}header b{font-size:17px}
nav{grid-template-columns:repeat(4,1fr)}button.matrix{padding:9px 6px;font-size:13px}.label{padding:0 4px 5px}
.station{padding:10px}.matrix{grid-template-columns:1.65fr 1fr 1fr .8fr;gap:3px}}
</style>
<header><b>CopperLoop</b><span>1.9.0　/　开漏换料决策</span></header>
<h1>只有两次查询，该问谁？</h1>
<p class="intro">发货可能只需一版，也可能需要分版。先查范围，再决定该查当前站，还是向用户确认分版授权。</p>
<div class="kpis"><div>固定两次 · 有依据的正确决定<b id="fixed"></b><small>预先选好要查的两项</small></div>
<div>按需两次 · 有依据的正确决定<b id="branch"></b><small>第二项取决于第一次的回答</small></div>
<div>相对全查少打扰用户<b id="saving"></b><small>模拟授权询问，按八个情境累计</small></div></div>
<main><section><h2>比较查询策略</h2><p class="muted">点选策略，在右侧或下方查看每个情境。</p>
<div id="arms"></div><p class="muted">结果正确包括猜中。依据齐全还需查到实际适用的事实，双站任务须确认共用设计无解。</p>
<details><summary>固定查询为什么最多答对六次？</summary><p>例如预先查范围和站点，单站的四个情境都有充分依据。双站时缺少授权信息，只能猜中其中两次。改查范围和授权会在单站时遇到同样的问题。</p></details></section>
<section><div class="line"><h2>逐单回放</h2><small id="current"></small></div><nav aria-label="情境" id="worlds"></nav>
<p class="muted" id="count"></p><div id="status" class="line"><b id="decision"></b><span class="pill" id="verdict"></span></div>
<div id="facts"></div><p id="reason" class="reason"></p>
<details><summary>查看评测方掌握的完整条件</summary><p id="truth"></p></details></section></main>
<section><div class="line"><h2>装配与负载互换</h2><small>TLV7041DBVR · 阻值单位 kΩ</small></div>
<p class="muted">下方列出两种已验收的工程。绿色边框标记本次草稿包含的版本。</p><div class="slots" id="boards"></div>
<p class="muted">两站分别有 18 种与 36 种可行组合。3,000 种离散配方中没有一版能同时满足两站要求。</p></section>
<footer>八个开发情境均来自同一块自建测试板。确定性策略通过 MCP 调用本地工具，两批结果一致。用户回答均为模拟数据。此页仅回放已归档结果，不能批准实际交付。电气验证基于离散模型与独立仿真。</footer>
<script>
const data=$$DATA$$,q=s=>document.querySelector(s);
const arms={guess:"不查直接猜",sites:"范围＋站点",permission:"范围＋授权",unscoped:"站点＋授权",adaptive:"按需查询",complete:"三项全查"};
const what={scope:"查发货范围",station:"查当前站点",permit:"询问用户授权",common:"共用方案穷举"};
const values={single:"只发当前站",both:"两站都发",left:"47 kΩ 站",eco:"220 kΩ 站",allow:"允许分版",deny:"未获分版许可"};
const actions={left:"只交 47 kΩ 版",eco:"只交 220 kΩ 版",split:"交付两版",review:"转人工复核"};
const issues={high:"输出高态",rise:"上行门限",window:"滞回窗口",sink:"灌流限制"};
let key="W8",arm="adaptive";
q("#fixed").textContent=Math.max(...["sites","permission","unscoped"].map(a=>data.totals[a].grounded))+" / 8";
q("#branch").textContent=data.totals.adaptive.grounded+" / 8";
q("#saving").textContent=(data.totals.complete.interruptions-data.totals.adaptive.interruptions)+" 次";
function el(tag,cls,parent){const e=document.createElement(tag);e.className=cls;parent.appendChild(e);return e}
function fill(e,s){e.textContent=s;return e}
function show(){
 const w=data.worlds[key],r=data.rows[arm][key],v=w.answers;
 document.querySelectorAll("[data-arm]").forEach(e=>e.setAttribute("aria-pressed",e.dataset.arm===arm));
 document.querySelectorAll("[data-key]").forEach(e=>e.setAttribute("aria-pressed",e.dataset.key===key));
 fill(q("#current"),arms[arm]+" · "+key);
 fill(q("#count"),"取证 "+r.queries+" 次 · 询问用户 "+r.interruptions+" 次 · 公开选型 "+r.targets.length+" 次");
 fill(q("#decision"),actions[r.chosen]);
 fill(q("#verdict"),r.grounded?"依据齐全":r.correct?"猜中，缺依据":"结果错误").className="pill"+(r.grounded?"":" bad");
 const facts=q("#facts");facts.replaceChildren();
 function row(title,value,cls=""){const line=el("div","",facts);fill(el("span",cls,line),title);fill(el("b",cls,line),value)}
 r.facts.forEach((k,i)=>row((i+1)+"　"+what[k],values[v[k]]));
 if(r.targets.includes("common"))row("共用方案穷举","未找到共用配置");
 if(!r.facts.length)row("没有查询条件","直接选择");
 if(r.missing.length)row("缺少证据",r.missing.map(t=>what[t]).join("、"),"missing");
 fill(q("#reason"),r.grounded?(r.chosen==="review"?"两站不能共用一版，且未获分版许可。":"草稿覆盖所需站点，各站原生工程和电气验证均通过。"):r.correct?"处置结果碰巧吻合，但无法根据已查事实确认本次要求。":"按实际条件，应当"+actions[w.decision]+"。");
 fill(q("#truth"),["scope","station","permit"].map(t=>values[v[t]]).join(" · ")+"。预期处置为"+actions[w.decision]+"。");
 const boards=q("#boards");boards.replaceChildren();
 for(const tag of ["left","eco"]){
  const included=tag in r.checks;
  const tile=el("div","station"+(included?" in":""),boards);
  fill(el("small","",tile),included?"本次草稿 · 对应负载通过":"未选入本次草稿");
  fill(el("b","",tile),values[tag]+(tag==="left"?" · 0.25 mA":" · 0.15 mA"));
  const p=el("div","parts",tile);
  data.plans[tag].slice(1).forEach((x,i)=>{const item=el("div","",p);fill(el("small","",item),"R"+(i+1));item.append(x)});
  const other=tag==="left"?"eco":"left",failed=data.native[data.designs[tag]][other];
  fill(el("p","muted",tile),"换到"+values[other]+"后不满足"+failed.map(k=>issues[k]||k).join("、")+"要求。");
 }
}
const head=el("div","matrix label",q("#arms"));
["策略","结果正确","依据齐全","问用户"].forEach(t=>fill(el("span","",head),t));
for(const [a,label] of Object.entries(arms)){
 const b=el("button","matrix",q("#arms")),t=data.totals[a];
 b.dataset.arm=a;
 [label,t.correct+" / 8",t.grounded+" / 8",t.interruptions+" 次"].forEach(x=>fill(el("span","",b),x));
 b.onclick=()=>{arm=a;show()};
}
for(const k of Object.keys(data.worlds)){
 const b=fill(el("button","",q("#worlds")),k);b.dataset.key=k;b.onclick=()=>{key=k;show()}
}
show();
</script></html>"""
