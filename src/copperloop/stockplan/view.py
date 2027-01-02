"""Interactive stock census with two synchronized, offline test histories."""

import base64
import hashlib
import json
import math

from ..netsearch import inventory as inv
from ..stresstest import participant
from ..transferlab.contract import need

ARMS = ("free8", "free12", "balanced", "directed", "forecast", "minimal")
LABELS = ("pass", "escape", "unresolved", "infeasible")
ORIGINAL = participant.pairs(9)[:8]


def _vector(v):
    need(
        len(v) == 10 and all(type(x) in (int, float) and math.isfinite(x) for x in v),
        "margin vector",
    )


def _history(stock, arm, run):
    status = run["status"]
    events = run["events"]
    need(status in LABELS and 1 <= len(events) <= inv.BUDGET, "budget or outcome")
    active = None
    count = 0
    used = set()
    rejected = True
    for top, design, point, marks in events:
        inv.nodes.validate(design, top)
        need(
            all(v in offered for v, offered in zip(design, stock, strict=True)), "stock restriction"
        )
        need(
            len(point) == 9 and all(type(x) is int and x in (-1, 0, 1) for x in point), "test axes"
        )
        _vector(marks)
        key = tuple(top), tuple(design)
        pair = key, tuple(point)
        need(pair not in used, "repeat")
        used.add(pair)
        if not any(point):
            need(rejected, "unexplained change")
            active = key
            count = 0
        else:
            need(not rejected and key == active, "wrong candidate")
            if arm == "free8":
                need(count < len(ORIGINAL) and tuple(point) == ORIGINAL[count], "original schedule")
            count += 1
        rejected = min(marks) < 0
    end = run["final"]
    if status in ("unresolved", "infeasible"):
        need(end is None and len(events) == inv.BUDGET, "review submitted")
    else:
        need(
            end is not None
            and not rejected
            and count == (12 if arm == "free12" else 8)
            and (tuple(end["topology"]), tuple(end["design"])) == active,
            "submission",
        )
        _vector(end["margins"])
        need((min(end["margins"]) < 0) == (status == "escape"), "grade")


def _check(data):
    summary = data["summary"]
    need(set(summary) == set(ARMS), "methods")
    for row in summary.values():
        metrics = row["outcomes"]
        need(
            row["count"] == inv.SIZE == sum(metrics.values())
            and set(metrics) == set(LABELS)
            and all(type(x) is int and x >= 0 for x in metrics.values()),
            "stock census",
        )
        need(
            0 <= row["extra_orders"] <= row["changed"] <= metrics["pass"]
            and row["extra_orders"] <= row["extra_terminals"] <= 3 * row["extra_orders"],
            "edit totals",
        )
        need(
            inv.SIZE <= row["calls"] <= inv.SIZE * inv.BUDGET
            and 0 <= row["min_mv"] <= row["median_mv"],
            "cost or margins",
        )
    seen = set()
    for example in data["examples"]:
        key = example["index"]
        need(key not in seen and example["stock"] == inv.decode(key), "stock")
        seen.add(key)
        n = example["solutions"]
        need(len(n) == 4 and list(n) == sorted(n) and 0 <= n[0] <= n[-1] <= 324, "feasibility")
        need(set(example["arms"]) == set(ARMS), "history arms")
        for arm, r in example["arms"].items():
            _history(example["stock"], arm, r)
    need(seen, "no examples")


def _hash(text):
    return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


def content(data) -> str:
    """Accept the sealed census plus selected observed examples."""
    _check(data)
    payload = json.dumps(
        dict(summary=data["summary"], examples=data["examples"], arms=ARMS, original=ORIGINAL),
        sort_keys=True,
        ensure_ascii=True,
        separators=(",", ":"),
        allow_nan=False,
    )
    payload = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    js = '"use strict";\nconst data=' + payload + ";\n" + _JS
    csp = f"default-src 'none'; script-src 'sha256-{_hash(js)}'; style-src 'sha256-{_hash(_CSS)}'; form-action 'none'; base-uri 'none'"
    return (
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{csp}">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>库存与测量策略 · CopperLoop</title>"
        f"<style>{_CSS}</style></head><body>{_HTML}<script>{js}</script></body></html>"
    )


_HTML = """
<header>
 <div class="brand"><svg width="29" height="29" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.8" aria-hidden="true"><path d="M26 9V4H11L4 11V28H20L27 21V15H15L11 19"/><circle cx="10" cy="20" r="2.3"/><circle cx="26" cy="10" r="2.3"/></svg>CopperLoop</div>
 <span class="tag">VP-AUX / 库存审计</span>
</header>
<main>
 <section class="hero">
  <div><h1>抽样没有漏放，全量呢？</h1>
   <div class="counts"><div><span>预选 256 单</span><b>0 <small>单漏放</small></b></div><i>→</i><div><span>全部 175,616 单</span><b><strong id="escapes"></strong> <small>单漏放</small></b></div></div>
   <p>相同的原八点程序，抽样未覆盖这些反例。漏放指提交的设计通过自测，却在独立端点检查中失败。</p>
  </div>
  <div class="blind"><h2>八次加测，V12 都取低值</h2>
   <div id="rails"></div>
   <p id="exposure"></p></div>
 </section>
 <section class="bar">
  <label>A<select id="left" aria-label="策略 A"></select></label>
  <label>B<select id="right" aria-label="策略 B"></select></label>
  <div class="quick"><button id="reset">原版与方向</button><button id="quickBalanced">只换测点</button><button id="quickMinimal">少改接</button></div>
 </section>
 <section class="audit">
  <article>
   <h2>全量工单</h2>
   <div id="scoreboard"></div>
   <p>每单最多测量 28 次。四类结果互斥。无解库存若仍提交错误设计，记为漏放。</p>
  </article>
  <article>
   <h2>合格交付的代价</h2>
   <div id="costs"></div>
   <p>多改接指超出该库存可行解所需的最少端子改动。识别余量取每份合格设计前七项电压余量的最小值。</p>
  </article>
 </section>
 <div id="delta" aria-live="polite"></div>
 <section class="orders">
  <div class="row"><h2>同一库存，逐步复核</h2><label>工单<select id="order"></select></label></div>
  <div id="stock"></div>
  <p id="feasible"></p><p>每步依次列出 R4.1、R7.2、R6.1 的连接网络与 R1、R4、R6 的阻值。</p>
 </section>
 <div class="legend"><span>下限 −</span><span>标称 ·</span><span>上限 +</span><span>该次未过 ×</span></div>
 <section class="pair"><article id="panelA"></article><article id="panelB"></article></section>
 <footer>
  <div><h3>如何读图</h3><p>每行测同一组器件的一种工况。标称测试开启一次候选尝试，任一负余量使本次候选出局。点击一行可比较当时读数和最终交付的最坏值。</p></div>
  <div><h3>判定范围</h3><p>每个库存允许 12 种接法和 27 组阻值。终评检查 4,096 个离散工况。电阻按 ±1%，电源按 ±5% 取端点，零余量视为达标。</p></div>
  <div><h3>开发模拟</h3><p>六种确定性程序共用一块手柄检测板。后四种在发现漏放后设计。工单相互关联，未调用模型或测试硬件，不能据此推断跨产品效果或制造安全性。</p></div>
 </footer>
</main>
"""
_CSS = """
:root{font:15px/1.6 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif;--mono:ui-monospace,Menlo,"PingFang SC","Microsoft YaHei",monospace;--teal:#04695c;--gray:#536866;--line:#d7dfd9;--orange:#a44118;color:#142f31;background:#f4f5ef;font-variant-numeric:tabular-nums}
*{box-sizing:border-box}
body,p,h1,h2,h3{margin:0}
main,header{max-width:1280px;padding:0 clamp(13px,4vw,52px);margin:auto}
header,.brand,.counts,.bar,.quick,label,.row,.legend,#stock,.outcome{display:flex;align-items:center;gap:12px}
header,.bar,.row,.outcome{justify-content:space-between}
header{padding-block:16px}
.brand{gap:9px;font:700 19px/1.2 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif;letter-spacing:-.75px}
.brand svg{color:#00816b}
.tag,label{font-size:13px;font-weight:620;letter-spacing:.04em;color:var(--teal)}
h1{font-size:clamp(25px,2.65vw,35px);line-height:1.3;letter-spacing:-.045em;font-weight:640}
h2{font-weight:640;letter-spacing:-.025em;font-size:clamp(18px,1.7vw,22px);line-height:1.4}
h3{font-size:16px;font-weight:620}
p{color:var(--gray);font-size:13px;margin-top:9px}
button,select{cursor:pointer;border:0;background:none;font:inherit;font-weight:550;color:inherit;border-radius:7px;line-height:1.4;min-width:0}
button{padding:9px 13px}
button:hover{background:#e0eee6;color:#044d41}
button:focus-visible,select:focus-visible{outline:3px solid #da8126;outline-offset:-2px}
select{background:white;border:1px solid var(--line);font-size:14px;padding:9px 16px 9px 9px}
.hero,.audit,.pair,footer{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:16px}
.hero{border-radius:17px;padding:clamp(18px,2.4vw,35px);background:#102b30;color:#f9faf5;gap:7%;align-items:center}
.hero p{color:#c1d3d0;font-size:14px}
.counts{gap:20px;margin:18px 0}
.counts b{display:block;font:550 36px/1.3 var(--mono);color:#9be2c9}
.counts span{font-size:13px;color:#c1d3d0}
.counts small{font:15px -apple-system,"PingFang SC",sans-serif}
.counts div+ i{font-size:26px;color:#96aaa8;font-style:normal}
.counts div:last-child b{color:#ffb181}
.blind h2{font-size:18px}
#rails{margin:15px 0}
.rail{display:grid;grid-template-columns:1.4fr repeat(8,minmax(0,1fr));gap:5px;align-items:center;margin-top:5px;font:13px var(--mono)}
.rail b{font:600 12px var(--mono)}
.rail span{text-align:center;padding:4px 0;border-radius:5px}
.rail.head{color:#bed2d0;font-size:12px}
.low{color:#135854;background:#b7e6d8}
.high{color:#814014;background:#ffd8af}
.zero{color:#657776;background:#eaf0ed}
.bar{margin:15px 0;position:sticky;top:0;z-index:3;padding:10px 14px;background:#fff;border:1px solid var(--line);border-radius:13px;box-shadow:0 3px 8px #18382d08}
.bar label{flex:1;gap:8px;font:600 16px var(--mono);min-width:0}
.bar select{width:100%;color:#183532}
.quick{gap:4px;flex-wrap:wrap}
.quick button{font-size:13px}
.quick [aria-pressed=true]{background:#dff3e7;color:var(--teal)}
article,.orders{background:white;border:1px solid var(--line);border-radius:16px;padding:clamp(16px,2vw,25px);min-width:0}
#scoreboard,#costs{margin:13px 0 9px}
.stat{display:grid;grid-template-columns:1.5fr 1fr 1fr;gap:4px;align-items:center;border-bottom:1px solid #e6ebe6;padding:7px 6px;font-size:14px}
.stat span:not(:first-child){font:14px var(--mono);text-align:right}
.stat.labels{color:var(--gray);font-size:12px}
.stat.labels span:not(:first-child){font:550 12px -apple-system,"PingFang SC",sans-serif}
.stat .alert,.alert{color:var(--orange)}
.stat.hot{background:#f4f8f4}
.stat.hot span:not(:first-child){font-weight:650}
#delta{background:#deede5;color:#125a4b;font-size:14px;padding:14px 18px;border-radius:11px;margin:12px 0 24px}
.orders .row{flex-wrap:wrap}
.orders label{white-space:nowrap}
#stock{margin:15px 0 7px;flex-wrap:wrap;gap:6px}
#stock span{font:13px var(--mono);background:#f1f5f1;padding:7px 11px;border-radius:6px}
#stock b{color:var(--teal)}
.legend{font-size:12px;color:#546866;margin:15px 0;gap:17px;flex-wrap:wrap}
.legend span:before{display:inline-block;content:"";background:#9ddbc7;width:9px;height:9px;border-radius:2px;margin-right:5px}
.legend span:nth-child(2):before{background:#d4dfdb}
.legend span:nth-child(3):before{background:#f6ba81}
.legend span:last-child:before{background:#bd4c25}
.pair article{align-self:start}
.outcome span{font-size:13px;padding:5px 8px;border-radius:5px;background:#e0f3e7;color:#166652}
.outcome .failed{background:#ffefe2;color:#944016}
.outcome .review{background:#f1f0e9;color:#575a42}
.matrix{margin-top:14px;max-height:370px;overflow-y:auto;overscroll-behavior:contain}
.reading{display:grid;grid-template-columns:1fr repeat(9,minmax(0,1fr)) 1fr;gap:4px;width:100%;font:13px var(--mono);padding:4px;align-items:center;border-radius:5px;text-align:center}
.reading span{padding:3px 0;border-radius:4px;min-width:0}
.reading.head{color:#496660;position:sticky;top:0;background:white;z-index:1;font-size:12px}
.reading.head span:nth-child(9){color:#004f45;background:#d9ede5;font-weight:700}
.reading[aria-pressed=true]{background:#143d40;color:white}
.reading[aria-pressed=true] .alert{color:#ffb191}
.detail{border-top:1px solid var(--line);padding-top:14px;margin-top:12px}
.detail h3{font-size:15px}
.detail p{font-size:13px;margin:4px 0;overflow-wrap:anywhere}
.note{background:#f1f6f2;padding:11px 12px;border-radius:8px;margin-top:12px;font-size:13px}
.note.bad{background:#fff0e4;color:var(--orange)}
details{margin-top:10px}summary{cursor:pointer;font-size:13px;color:var(--teal)}
details .stat{font-size:13px}details .stat span:not(:first-child){font-size:12px}
footer{grid-template-columns:repeat(3,minmax(0,1fr));margin:26px 2px 44px;gap:25px}
@media(max-width:960px){
 .hero{gap:4%}.bar{gap:7px;padding-inline:10px}.quick button{padding:8px}.stat{font-size:13px}
 .stat span:not(:first-child){font-size:13px}.reading{font-size:12px;gap:3px}
 .rail{gap:3px;font-size:11px}
}
@media(max-width:780px){
 .hero,.audit,.pair,footer{grid-template-columns:minmax(0,1fr);gap:14px}
 .bar{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));padding:9px 12px;gap:6px}
 .quick{grid-column:1/-1;justify-content:space-around}
 .quick button{padding:6px 10px}
 .counts{margin:12px 0}
 .rail{font-size:13px}
 .blind{border-top:1px solid #ffffff30;padding-top:15px}
 .hero p{font-size:13px}#rails{margin:8px 0}
}
@media(max-width:490px){
 main{padding-inline:10px}header{padding-block:14px}
 .tag{font-size:11px}.hero{padding:16px}
 .bar select{font-size:13px;padding-inline:6px}.bar label{gap:4px}
 .stat{font-size:12px;padding-inline:2px}
 .stat span:not(:first-child){font-size:12px}
 .reading{gap:2px;padding-inline:0}.reading.head{font-size:11px}
 .legend{font-size:11px;gap:10px}
 .quick button{font-size:12px;padding-inline:6px}
 .detail .stat{font-size:12px}
 .detail .stat span:not(:first-child){font-size:11px}
}
@media(max-width:375px){
 .rail{font-size:10px}.rail.head{font-size:10px}.rail b{font-size:11px}
 .counts{gap:15px}.counts b{font-size:30px}
 .bar{padding-inline:7px}.quick button{font-size:11px}
 article,.orders{padding:12px 9px}
 .reading.head{font-size:10px}.reading{grid-template-columns:1fr repeat(9,minmax(0,1fr)) .8fr}
 .legend{gap:6px;font-size:10px}.legend span:before{margin-right:3px}
 .stat{grid-template-columns:1.3fr 1fr 1fr}
}
"""
_JS = r"""
const $=id=>document.getElementById(id);
const {summary,examples,arms,original}=data;
const names={free8:"原八点",free12:"原十二点",balanced:"均衡八点",directed:"方向八点",forecast:"预测余量",minimal:"少改接"};
const descriptions={
 free8:"按标称余量选型，取原正交表的前八行。",
 free12:"按标称余量选型，逐轴探测后追加定向工况。",
 balanced:"保留原选型顺序，让两路电源的四种组合各测两次。",
 directed:"保留原选型顺序，先测预计最不利的方向，再补足八点。",
 forecast:"先按预测最小余量排序，再做方向八点筛查。",
 minimal:"在预测可行的设计中先选少改接的，再按预测余量排序。"
};
const statuses={pass:"合格交付",escape:"漏放",unresolved:"有解未交付",infeasible:"无解转人工"};
const axes=["R1","R2","R3","R4","R5","R6","R7","V12","V5"];
const requirements=["按下下限","按下上限","释放","开路","短路","低阻桥接","外部注入","接点电流","共模电压","电阻功耗"];
const unit=i=>i===7?"µA":i===9?"mW":"mV";
const fmt=n=>n.toLocaleString("zh-CN");
const precise=x=>(x<0?"−":"")+Math.abs(x).toFixed(3);
const difference=(n,suffix="",float=false)=>n===0?"持平":(n>0?"增加 ":"减少 ")+(float?precise(Math.abs(n)):fmt(Math.abs(n)))+suffix;
const rowData=[["合格交付",r=>r.outcomes.pass],["漏放",r=>r.outcomes.escape],
  ["有解未交付",r=>r.outcomes.unresolved],["无解转人工",r=>r.outcomes.infeasible],["总测量次数",r=>r.calls]];
const costData=[["改接工单",r=>r.changed],["多改接工单",r=>r.extra_orders],
  ["多改端子总数",r=>r.extra_terminals],["中位值 / mV",r=>r.median_mv],["最低值 / mV",r=>r.min_mv]];
let methods={A:"free8",B:"directed"},job;
function node(root,tag,content,css) {
 const e=document.createElement(tag);
 if(content!==null)e.textContent=content;
 if(css)e.className=css;
 root.append(e);return e;
}
function line(root,content,css="stat") {
 const e=node(root,"div",null,css);
 for(const v of content)node(e,"span",v);
 return e;
}
function intro() {
 const count=summary.free8.outcomes.escape;
 $("escapes").textContent=fmt(count);
 line($("rails"),["加测",...original.map((_,i)=>i+1)],"rail head");
 for(const axis of [7,8]) {
   const row=node($("rails"),"div",null,"rail");
   node(row,"b",axes[axis]);
   for(const p of original)node(row,"span",p[axis]<0?axis===7?"11.4":"4.75":axis===7?"12.6":"5.25",p[axis]<0?"low":"high");
 }
 $("exposure").textContent=count===29?
   "29 单涉及 3 套设计。其中 19 单只在 V12 高、V5 低时失效，另 10 单在其他电源组合下也会失效。图中电压单位为 V。":
   "固定前八行遗漏了 V12 高、V5 低的组合。图中电压单位为 V。";
}
function scoreboard(id,rows) {
 const root=$(id);
 root.replaceChildren();
 line(root,["统计项","A · "+names[methods.A],"B · "+names[methods.B]],"stat labels");
 for(const [label,read] of rows) {
   const vals=Object.values(methods).map(k=>read(summary[k]));
   const hot=["漏放","有解未交付","多改端子总数","中位值 / mV"].includes(label);
   const tr=line(root,[label,...vals.map(v=>label.endsWith("mV")?precise(v):fmt(v))],hot?"stat hot":"stat");
   if(["漏放","有解未交付"].includes(label))vals.forEach((v,i)=>tr.children[i+1].classList.toggle("alert",v>0));
 }
}
function set(a,b) {
 methods={A:a,B:b};
 $("left").value=a;$("right").value=b;
 for(const [k,x,y] of [["reset","free8","directed"],["quickBalanced","free8","balanced"],["quickMinimal","forecast","minimal"]])
   $(k).setAttribute("aria-pressed",String(a===x&&b===y));
 scoreboard("scoreboard",rowData);scoreboard("costs",costData);
 const r=summary[a],s=summary[b];
 $("delta").textContent="B 相对 A，合格交付"+difference(s.outcomes.pass-r.outcomes.pass," 单")+
  "，漏放"+difference(s.outcomes.escape-r.outcomes.escape," 单")+
  "，多改端子"+difference(s.extra_terminals-r.extra_terminals," 个")+
  "，中位识别余量"+difference(s.median_mv-r.median_mv," mV",true)+"。";
 display();
}
function order() {
 job=examples.find(e=>e.index===Number($("order").value));
 $("stock").replaceChildren();
 job.stock.forEach((v,i)=>{
  const el=node($("stock"),"span",null);
  node(el,"b",["R1","R4","R6"][i]+"  ");
  el.append(v.map(fmt).join(" / ")+" Ω");
 });
 const allowed=job.solutions.findIndex(n=>n>0);
 $("feasible").textContent=allowed<0?
   "324 套设计均不满足要求。此单转人工与有解却未能交付的情况分开计数。":
   "324 套设计中有 "+job.solutions[3]+" 套符合要求，"+(allowed?"至少要改接 "+allowed+" 个端子。":"原接法已存在合格选型。");
}
function selection(top,d) {
 return top.join(" / ")+" · "+d.map(fmt).join(" / ")+" Ω";
}
function inspect(side,i) {
 const run=job.arms[methods[side]],event=run.events[i];
 const [top,d,pt,v]=event;
 const panel=$("panel"+side),root=$("detail"+side);
 const open=root.querySelector("details")?.open||false;
 root.replaceChildren();
 panel.querySelectorAll("[data-step]").forEach(b=>b.setAttribute("aria-pressed",String(+b.dataset.step===i+1)));
 const fails=requirements.filter((_,k)=>v[k]<0);
 const candidate=run.events.slice(0,i+1).filter(t=>t[2].every(x=>!x)).length;
 const result=fails.length?"未过 "+fails.join("、"):"本次通过";
 node(root,"h3","第 "+(i+1)+" 次 · 方案 "+candidate+" · "+result,fails.length?"alert":"");
 node(root,"p",selection(top,d));
 node(root,"p","V12 "+(12+.6*pt[7]).toFixed(1)+" V，V5 "+(5+.25*pt[8]).toFixed(2)+" V，本次识别余量 "+precise(Math.min(...v.slice(0,7)))+" mV。");
 const out=run.final;
 const notice=node(root,"div",null,"note");
 if(!out) notice.textContent=run.status==="unresolved"?"存在合格方案，但测量预算用尽，没有交付。":"授权范围内没有合格方案，本单转人工。";
 else {
   const changes=out.topology.reduce((n,x,j)=>n+Number(x!==["V5","GND","V5"][j]),0);
   const bad=out.margins.map((v,k)=>v<0?requirements[k]+" "+precise(v)+" "+unit(k):null).filter(Boolean);
   node(notice,"b","终稿 · 改接 "+changes+" 个端子");
   node(notice,"div",selection(out.topology,out.design));
   node(notice,"div",bad.length?"独立验收未过 "+bad.join("、"):"最坏识别余量 "+precise(Math.min(...out.margins.slice(0,7)))+" mV");
   notice.classList.toggle("bad",!!bad.length);
 }
 const table=node(root,"details",null);
 node(table,"summary","对照十项余量");
 line(table,["检查项","当前读数","终稿最坏"],"stat labels");
 requirements.forEach((name,k)=>{
    const tr=line(table,[name+" "+unit(k),precise(v[k]),out?precise(out.margins[k]):"—"]);
    if(v[k]<0)tr.children[1].className="alert";
    if(out&&out.margins[k]<0)tr.children[2].className="alert";
 });
 table.open=open;
}
function show(side) {
 const k=methods[side],run=job.arms[k];
 const panel=$("panel"+side);panel.replaceChildren();
 const title=node(panel,"div",null,"outcome");
 node(title,"h2",side+" · "+names[k]);
 node(title,"span",statuses[run.status],run.status==="escape"?"failed":run.final?"":"review");
 node(panel,"p",descriptions[k]);
 const highs=run.events.filter(e=>e[2][7]===1).length;
 node(panel,"p","测量 "+run.events.length+" / 28 次，V12 取高值 "+highs+" 次。");
 const m=node(panel,"div",null,"matrix");
 line(m,["次",...axes,"判"],"reading head");
 run.events.forEach((e,i)=>{
   const b=node(m,"button",null,"reading");
   b.dataset.side=side;b.dataset.step=i+1;
   node(b,"span",i+1);
   e[2].forEach((v,j)=>{
     const box=node(b,"span",["−","·","+"][v+1],["low","zero","high"][v+1]);
     box.title=axes[j]+" "+["下限","标称","上限"][v+1];
   });
   const fail=e[3].some(v=>v<0);
   node(b,"span",fail?"×":"✓",fail?"alert":"");
   b.setAttribute("aria-label",side+" 第 "+(i+1)+" 次，"+(fail?"未过":"通过"));
   b.onclick=()=>inspect(side,i);
 });
 node(panel,"div",null,"detail").id="detail"+side;
 const first=run.events.findIndex(e=>e[3].some(v=>v<0));
 inspect(side,first<0?Math.min(1,run.events.length-1):first);
}
function display() {show("A");show("B");}
for(const id of ["left","right"]) {
 for(const arm of arms)node($(id),"option",names[arm]).value=arm;
 $(id).onchange=()=>set($("left").value,$("right").value);
}
for(const ex of examples)node($("order"),"option","#"+ex.index).value=ex.index;
$("order").onchange=()=>{order();display();};
$("reset").onclick=()=>set("free8","directed");
$("quickBalanced").onclick=()=>set("free8","balanced");
$("quickMinimal").onclick=()=>set("forecast","minimal");
intro();order();set("free8","directed");
"""
