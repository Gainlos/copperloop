"""Offline budget and witness explorer for the two public development tasks."""

import base64
import hashlib
import json
import math

from ..transferlab.contract import need
from . import study

ARMS = study.client.ARMS
BUDGETS = tuple(str(n) for n in study.COSTS)


def _results(results):
    need(results.keys() == study.LABELS.keys(), "products")
    for product, item in results.items():
        arms = item["arms"]
        need(set(arms) == set(ARMS) and set(item["sampling"]) == set(BUDGETS), "study arms")
        start = arms["sample"]["0"]
        for values in arms.values():
            need(set(values) == set(BUDGETS) and values["0"] == start, "budget prefix")
            prev = start
            for k in BUDGETS:
                row = values[k]
                by = row["by_requirement"]
                need(set(by) == set(study.LABELS[product]), "requirement coverage")
                need(
                    all(
                        sum(x[key] for x in by.values()) == row[key]
                        for key in ("violations", "missed", "false_alarm")
                    ),
                    "requirement totals",
                )
                need(
                    0 <= row["escaped"] <= row["released"] <= item["designs"]
                    and row["released"] - row["escaped"] + row["false_reject"] + row["defective"]
                    == item["designs"]
                    and row["escaped"] <= row["missed"] <= row["violations"]
                    and all(row[t] == start[t] for t in ("defective", "violations"))
                    and all(row[t] <= prev[t] for t in ("released", "escaped", "missed")),
                    "design totals",
                )
                prev = row
        for k, sample in item["sampling"].items():
            for key in ("escaped", "missed"):
                span = sample[key]
                need(
                    all(
                        0 <= span["min"] <= v <= span["max"] <= start[key]
                        for v in (span["mean"], span["median"], arms["sample"][k][key])
                    ),
                    "order range",
                )


def _example(ex):
    family, _, _ = ex["case"]
    labels = ex["requirements"]
    need(tuple(labels) == tuple(study.LABELS[family]) and len(ex["axes"]) == 9, "labels")
    lookup = {tuple(p): v for p, v in ex["readings"]}
    need(len(lookup) == len(ex["readings"]) and lookup[study.ORIGIN] == ex["nominal"], "nominal")
    need(
        all(len(v) == len(labels) and all(math.isfinite(x) for x in v) for v in lookup.values()),
        "readings",
    )
    expected = ex["expected"]
    failed = ex["failures"]
    need(
        len(labels) == len(expected)
        and failed
        and [f["requirement"] for f in failed]
        == [k for k, v in zip(labels, expected, strict=True) if v < 0],
        "example failures",
    )
    for f in failed:
        i = labels.index(f["requirement"])
        need(
            f["nominal"] == ex["nominal"][i]
            and f["worst"] == expected[i]
            and tuple(f["signs"]) in study.CORNERS,
            "worst margin",
        )
    for arm in ARMS:
        trial = ex["trials"][arm]
        points = [study.ORIGIN, *map(tuple, trial["points"])]
        need(
            len(points) == len(set(points)) == 17 and set(points) <= lookup.keys(), "probe sequence"
        )
        observed = study.first([lookup[p] for p in points])
        need(
            observed == trial["first"]
            and all(observed[labels.index(f["requirement"])] == f["observed"][arm] for f in failed),
            "detection timing",
        )


def _hash(text):
    return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


def content(results: dict, examples: list[dict]) -> str:
    """Use sealed aggregate counts and replayed witnesses supplied by the caller."""
    _results(results)
    need(
        {x["case"][0] for x in examples} == set(results)
        and len({x["case"][1] for x in examples}) == len(examples),
        "examples",
    )
    for ex in examples:
        _example(ex)
    data = dict(results=results, examples=examples, costs=study.COSTS, arms=ARMS)
    payload = json.dumps(
        data, ensure_ascii=True, sort_keys=True, separators=(",", ":"), allow_nan=False
    )
    payload = payload.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    js = '"use strict";\nconst data=' + payload + ";\n" + _JS
    csp = f"default-src 'none'; script-src 'sha256-{_hash(js)}'; style-src 'sha256-{_hash(_CSS)}'; form-action 'none'; base-uri 'none'"
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{csp}">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>Self-test budgets · CopperLoop</title>"
        f"<style>{_CSS}</style></head><body>{_HTML}<script>{js}</script></body></html>"
    )


_HTML = """
<header>
 <div class="brand"><svg width="29" height="29" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.8" aria-hidden="true"><path d="M26 9V4H11L4 11V28H20L27 21V15H15L11 19"/><circle cx="10" cy="20" r="2.3"/><circle cx="26" cy="10" r="2.3"/></svg>CopperLoop</div>
 <span class="eyebrow">SELF-TEST LAB</span>
</header>
<main>
 <section class="intro">
  <div><h1>What slips through self-tests?</h1>
   <p>Two previously seen products. Deterministic programs only. No model calls or hardware tests.</p>
  </div>
  <div class="switch" aria-label="Product" role="group">
   <button data-product="hub">DW-HUB</button><button data-product="lever">VP-AUX</button>
  </div>
 </section>
 <div class="bar">
  <div>
   <span>Extra tests</span>
   <div class="switch" role="group" aria-label="Extra tests" id="costs"></div>
  </div>
  <div id="picker" class="switch" role="group" aria-label="Test selection method"></div>
 </div>
 <section class="caption"><b id="product"></b><span id="quantity"></span></section>
 <section class="pair" aria-live="polite">
  <article class="green">
   <h2>Defective designs released</h2>
   <div class="metric"><strong id="escaped"></strong><span id="issued"></span></div>
   <p>A design escapes only when the program finds no failures and the endpoint check finds at least one.</p>
   <div id="designChart" class="chart"></div>
   <div class="range" id="designRange"></div>
  </article>
  <article class="orange">
   <h2>Failed requirements missed</h2>
   <div class="metric"><strong id="missed"></strong><span id="violations"></span></div>
   <p>Each failing requirement counts once per design, even if another failure already blocked that design.</p>
   <div id="failureChart" class="chart"></div>
   <div class="range" id="failureRange"></div>
  </article>
 </section>
 <p class="note">Select a chart cell to change the method and budget. Each chart scales its bars to its own nominal count. Ranges describe 64 sampling orders on the same designs. They do not estimate uncertainty across products.</p>
 <section class="audit">
  <div class="split">
   <div><span class="eyebrow">REQUIREMENT BREAKDOWN</span><h2 id="issueTitle"></h2><p id="issueSummary"></p></div>
   <div id="issues"></div>
  </div>
 </section>
 <section class="proof" id="proof">
  <div class="heading">
   <div><span class="eyebrow">INDIVIDUAL EVIDENCE</span><h2>Follow a failing requirement</h2></div>
   <div class="filters">
    <label>Design<select id="case"></select></label>
    <label>Failure<select id="requirement"></select></label>
   </div>
  </div>
  <div class="stats" aria-live="polite">
   <div><span>Design decision</span><b id="verdict"></b></div>
   <div><span>Nominal margin</span><b id="nominal"></b></div>
   <div><span>Lowest tested</span><b id="seen"></b></div>
   <div><span>Worst endpoint</span><b id="worst"></b></div>
  </div>
  <p id="status"></p>
  <div class="trail" id="trail"></div>
  <p class="note">N is the nominal reading. A negative margin detects this failure. Select any measured step in the budget to compare its nine settings with the worst endpoint.</p>
  <div class="reading"><b id="selected"></b><span id="margin"></span></div>
  <div id="axes"></div>
  <p class="note">− and + indicate lower and upper bounds. A dot means nominal. The reference scans all 512 endpoint combinations. It only certifies the listed discrete endpoints.</p>
 </section>
 <footer>
  <div><h3>Reading the budget</h3><p>Zero means nominal only. Higher budgets reuse the same test sequence up to the indicated step. Testing continues after the first failure. One point covers eight lever states or all required dock conditions, so probe counts do not measure elapsed time.</p></div>
  <div><h3>Selection methods</h3><p>Sample uses one fixed random order without replacement. Orthogonal uses a 16-row two-level array. Adaptive begins with nine one-axis probes and targets predicted failures before filling any remaining slots from the array.</p></div>
  <div><h3>Scope</h3><p>Counts cover related configurations and work orders from previously studied circuits. These sequences cannot establish an optimal budget, independent product replicates or performance on new products.</p></div>
 </footer>
</main>
"""
_CSS = """
:root{font:15px/1.48 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif;--mono:ui-monospace,Menlo,monospace;--teal:#04695c;--gray:#536866;--line:#d7dfd9;--orange:#a84418;color:#142f31;background:#f4f5ef;font-variant-numeric:tabular-nums}
*{box-sizing:border-box}
body,p,h1,h2,h3{margin:0}
main,header{max-width:1296px;padding:0 clamp(15px,4vw,53px);margin:auto}
header,.brand,.switch,.intro,.bar,.bar>div,.caption,.metric,.range,.heading,.filters,.reading{display:flex;align-items:center;gap:14px}
header,.intro,.bar,.range,.heading,.reading{justify-content:space-between}
header{border-bottom:1px solid var(--line);padding-block:19px}
.brand{gap:9px;font-weight:720;letter-spacing:-.75px;font-size:19px}
.brand svg{color:#00816b}
.eyebrow{font:600 11px/1.4 var(--mono);color:var(--teal);letter-spacing:1.1px}
.intro{margin:27px 0 22px;flex-wrap:wrap}
h1{font-size:clamp(28px,3.25vw,44px);line-height:1.12;letter-spacing:-.05em;font-weight:625}
h2{font-weight:620;letter-spacing:-.035em;font-size:clamp(20px,2vw,26px);line-height:1.2}
p{color:var(--gray);font-size:14px;margin-top:8px}
button,select{cursor:pointer;border:0;background:none;font:inherit;font-weight:550;color:inherit;border-radius:7px;line-height:1.2}
button{padding:10px 13px}
button:hover{background:#d5e9df}
button:focus-visible,select:focus-visible{outline:3px solid #da8126;outline-offset:-2px}
.switch{background:#e6e9e3;gap:2px;padding:4px;border-radius:10px;font-size:14px}
.switch [aria-pressed=true]{color:var(--teal);background:white;box-shadow:0 1px 4px #27342d1b}
.bar{position:sticky;top:0;z-index:3;border-radius:14px;background:#102b30;color:white;padding:12px 17px;font-size:14px;box-shadow:0 4px 12px #0e282510}
.bar .switch{background:#223e42;gap:2px}
.bar button{padding:10px 14px}
.bar button:hover{background:#466466}
.bar [aria-pressed=true]{background:#d8f2df;color:#094639}
.caption{margin:18px 2px 14px;gap:9px;flex-wrap:wrap;color:var(--gray);font-size:14px}
.caption b{color:#153533}
.pair,.split,.stats,footer{display:grid;gap:17px}
.pair{grid-template-columns:1fr 1fr}
article,.proof,.audit{background:white;border:1px solid var(--line);border-radius:16px;padding:clamp(17px,2.15vw,29px);min-width:0}
.green{--strong:var(--teal);--soft:#e5f3ec;--mid:#63ab91}
.orange{--strong:var(--orange);--soft:#fff0e5;--mid:#e79665}
article h2{font-size:clamp(19px,1.72vw,24px)}
article p{min-height:3em;max-width:60ch}
.metric{margin:14px 0 8px;color:var(--strong);gap:12px}
.metric strong{font-size:clamp(43px,4.8vw,63px);letter-spacing:-.055em;line-height:1.1;font-weight:590}
.metric span{font-weight:550;font-size:14px}
.chart{margin:19px 0;border-top:1px solid var(--line);padding-top:9px}
.chart>div{display:grid;grid-template-columns:1.6fr repeat(5,1fr);gap:4px;align-items:center}
.chart span{font-size:13px;padding:9px 0;color:var(--gray)}
.chart .head span:not(:first-child){text-align:center;font:12px var(--mono)}
.chart button{display:flex;flex-direction:column;gap:5px;padding:9px 5px 6px;align-items:center;font:500 14px var(--mono);min-width:0}
.chart button svg{width:90%;height:4px;background:#e7ebe7;border-radius:4px;fill:var(--mid)}
.chart [aria-pressed=true]{color:white;background:var(--strong)}
.chart [aria-pressed=true] svg{background:#fff3;fill:white}
.chart span.active{color:var(--strong);font-weight:700!important}
.range{background:var(--soft);color:var(--strong);border-radius:9px;gap:7px;padding:12px 14px;flex-wrap:wrap;font-size:13px}
.range b{font-size:14px}
.note{font-size:13px;line-height:1.6}
.pair+.note{margin:13px 2px 21px}
.audit{margin-bottom:17px}
.split{grid-template-columns:.95fr 1.5fr;gap:5%}
.split h2,.heading h2{margin-top:7px}
#issues{display:flex;align-items:center;gap:7px;flex-wrap:wrap;align-content:center}
#issues span{background:#f4f6f2;color:var(--gray);padding:8px 10px;border-radius:7px;font:12px var(--mono)}
#issues .unseen{color:#993d15;background:#fff0e5}
.heading{flex-wrap:wrap}
.filters{gap:11px;flex-wrap:wrap}
label{font-size:12px;color:var(--gray);display:flex;flex-direction:column;gap:4px}
select{font:14px var(--mono);border:1px solid var(--line);padding:9px 20px 9px 10px;background:white;color:#123432;width:100%;min-width:0}
.stats{grid-template-columns:repeat(4,1fr);margin:20px 0 10px;gap:9px}
.stats div{padding:14px 16px;border-radius:9px;background:#f1f5f0}
.stats span{color:var(--gray);display:block;font-size:13px;margin-bottom:6px}
.stats b{font:600 clamp(14px,1.5vw,19px) var(--mono);overflow-wrap:anywhere}
.negative{color:var(--orange)}
.trail{margin-top:17px;display:grid;grid-template-columns:repeat(17,1fr);gap:4px}
.trail button{font:13px var(--mono);padding:11px 0;color:var(--teal);background:#e9f5ed}
.trail .negative{background:#ffecdf;color:#983a12}
.trail [aria-pressed=true]{box-shadow:inset 0 0 0 2px currentColor;font-weight:700}
.trail button:disabled{color:#768683;background:#f4f5f2;cursor:default}
.reading{margin:18px 0 11px;flex-wrap:wrap;gap:4px}
.reading span{font:600 14px var(--mono)}
#axes>div{display:grid;grid-template-columns:1.25fr repeat(9,1fr);gap:5px;text-align:center;align-items:center}
#axes span{padding:8px 0;color:var(--gray);font-size:12px;text-transform:capitalize}
#axes span:first-child{text-align:left}
#axes b{font:600 16px var(--mono);padding:5px;color:var(--teal);background:#eef5f2;border-radius:5px}
#axes b.diff{background:#fff1e6;color:var(--orange)}
footer{grid-template-columns:repeat(3,1fr);margin:28px 3px 45px;gap:30px}
footer p{font-size:13px;line-height:1.56}h3{font-size:15px}
@media(max-width:960px){
.chart>div{grid-template-columns:2fr repeat(5,1fr);gap:2px}.chart button{font-size:13px;padding-inline:1px}
.chart span{font-size:12px}.bar button{padding:9px 11px}
.metric{gap:8px}.metric span{font-size:13px}.range{font-size:12px}
#axes span{font-size:11px}.stats div{padding:12px}
}
@media(max-width:780px){
.bar{flex-direction:column;gap:6px;padding:8px 12px;font-size:13px;align-items:stretch}
.bar>div{justify-content:space-between;gap:8px}.bar button{flex:1;padding:8px 10px;font-size:13px}
.pair,.split,footer{grid-template-columns:1fr;gap:14px}
article p{min-height:0}
.chart>div{gap:4px}.chart button{font-size:14px}
.range{font-size:13px}
.stats{grid-template-columns:repeat(2,minmax(0,1fr))}
.trail{grid-template-columns:repeat(9,1fr)}
#axes{display:grid;grid-template-columns:1.4fr 1fr 1fr;text-align:center;gap:6px}
#axes>div{grid-template-columns:1fr;grid-template-rows:31px repeat(9,30px);gap:4px}
#axes span{font-size:13px;text-align:center}#axes .head span{text-align:left}
}
@media(max-width:470px){
main{padding-inline:10px}.intro{margin:19px 4px 14px}.intro p{font-size:13px}
.bar{padding:7px}.bar button{padding-inline:7px}#costs button{min-width:31px}
.caption{font-size:13px;gap:1px 5px}.chart>div{grid-template-columns:2.1fr repeat(5,minmax(0,1fr));gap:2px}
.chart button,.chart span{font-size:12px}.chart .head span:not(:first-child){font-size:11px}
.range{font-size:12px;gap:3px}.filters{gap:6px;width:100%}.filters label{flex:1;min-width:0}
select{padding-inline:5px;font-size:13px}.stats span{font-size:12px}.stats b{font-size:13px}.stats div{padding:10px}
}
"""
_JS = r"""
const $=id=>document.getElementById(id);
const {costs,arms,examples,results}=data;
const names={adaptive:"Adaptive",orthogonal:"Orthogonal",sample:"Sample"};
const titles={hub:"DW-HUB  /  Port protection",lever:"VP-AUX  /  Lever sense"};
const number=value=>value.toLocaleString("en-US",{maximumFractionDigits:4});
const pretty=label=>label.replaceAll("_"," ");
const chosen=(el,b)=>el.setAttribute("aria-pressed",String(b));
const matched=(x,y)=>JSON.stringify(x)===JSON.stringify(y);
const first=(at,k)=>at!==null && at<=k;
let product="hub",cost=8,arm="orthogonal",example,failure,step=0;
function node(root,tag,content,css) {
  const el=document.createElement(tag);
  if(content!==null) el.textContent=content;
  if(css) el.className=css;
  root.append(el);return el;
}
function chart(id,key) {
  const root=$(id),head=node(root,"div",null,"head");
  node(head,"span","Extra tests");
  for(const k of costs) node(head,"span",k);
  for(const method of arms) {
    const row=node(root,"div",null);
    node(row,"span",names[method]);
    for(const k of costs) {
      const cell=node(row,"button",null);
      cell.dataset.method=method;cell.dataset.budget=k;cell.dataset.metric=key;
      cell.onclick=()=>{cost=k;arm=method;update();};
      const ns="http://www.w3.org/2000/svg";
      const bar=document.createElementNS(ns,"svg"),part=document.createElementNS(ns,"rect");
      bar.setAttribute("aria-hidden","true");part.setAttribute("height","100%");
      bar.append(part);cell.append(document.createTextNode(""),bar);
    }
  }
}
function refreshChart(id,key,range) {
  const d=results[product], max=d.arms.sample[0][key],root=$(id);
  [...root.children].forEach((row,i)=>{
    if(!i) [...row.children].forEach((s,j)=>s.classList.toggle("active",cost===costs[j-1]));
    else row.firstChild.classList.toggle("active",arms[i-1]===arm);
  });
  for(const b of root.querySelectorAll("button")) {
    const {method,budget}=b.dataset,n=d.arms[method][budget][key];
    b.firstChild.textContent=n;
    b.querySelector("rect").setAttribute("width",(max?100*n/max:0)+"%");
    chosen(b,arm===method&&cost===Number(budget));
    b.setAttribute("aria-label",[names[method],budget+" extra tests",n+
      (key==="escaped"?" escaped designs":" missed requirements")].join(", "));
  }
  const sample=d.sampling[cost][key];
  const target=$(range);
  target.replaceChildren();
  node(target,"b","64 orders · "+number(sample.min)+"–"+number(sample.max));
  node(target,"span","Median "+number(sample.median)+" · Mean "+number(sample.mean));
}
function aggregate() {
  const d=results[product],row=d.arms[arm][cost];
  $("product").textContent=titles[product];
  $("quantity").textContent=number(d.designs)+(product==="hub"?" configurations across 12 work orders":" resistor choices on one circuit")+
    " · "+number(row.defective)+" failed the endpoint check";
  $("escaped").textContent=number(row.escaped);
  $("issued").textContent="of "+number(row.released)+" released";
  $("missed").textContent=number(row.missed);
  $("violations").textContent="of "+number(row.violations)+" violations";
  refreshChart("designChart","escaped","designRange");
  refreshChart("failureChart","missed","failureRange");
  $("issueTitle").textContent=names[arm]+" · "+(cost?cost+" extra tests":"Nominal only");
  $("issueSummary").textContent="Missed / endpoint violations by requirement. "+
    number(row.false_reject)+" false rejections and "+number(row.false_alarm)+" false alarms.";
  const issues=$("issues");
  issues.replaceChildren();
  const ordered=Object.entries(row.by_requirement).sort((a,b)=>b[1].missed-a[1].missed);
  for(const [name,c] of ordered)
    node(issues,"span",pretty(name)+" "+number(c.missed)+"/"+number(c.violations),c.missed?"unseen":"");
}
function cases() {
  const list=examples.filter(ex=>ex.case[0]===product),drop=$("case");
  drop.replaceChildren();
  for(const ex of list)node(drop,"option",ex.case[1]).value=ex.case[1];
  const witness=list.find(ex=>ex.failures.some(f=>f.observed.orthogonal===null&&f.observed.adaptive!==null));
  drop.value=(witness||list[0]).case[1];
  requirements();
}
function requirements() {
  example=examples.find(ex=>ex.case[1]===$("case").value);
  const drop=$("requirement");
  drop.replaceChildren();
  for(const f of example.failures) node(drop,"option",pretty(f.requirement)).value=f.requirement;
  const later=example.failures.find(f=>f.nominal>=0);
  drop.value=(later||example.failures[0]).requirement;
  selectFailure();
}
function selectFailure() {
  failure=example.failures.find(f=>f.requirement===$("requirement").value);
  evidence();
}
function unit() {
  const key=failure.requirement;
  if(product==="hub")return ["feed","bleed","reference"].includes(key)?"µA":"mV";
  return key==="power"?"mW":key==="contact"?"µA":"mV";
}
function margin(v) {return (v>0?"+":"")+v.toFixed(6)+" "+unit();}
function point(i) {return i?example.trials[arm].points[i-1]:Array(9).fill(0);}
function reading(i) {
  const n=example.requirements.indexOf(failure.requirement);
  return example.readings.find(row=>matched(row[0],point(i)))[1][n];
}
function pick(i) {
  step=i;
  [...$("trail").children].forEach((b,k)=>chosen(b,k===step));
  $("selected").textContent=step?"Test "+step+" of "+cost:"Nominal reading";
  $("margin").textContent=margin(reading(step));
  const axes=$("axes");
  axes.replaceChildren();
  const head=node(axes,"div",null,"head");
  node(head,"span","Setting");
  for(const label of example.axes)node(head,"span",pretty(label));
  for(const [label,values] of [["Selected",point(i)],["Worst",failure.signs]]) {
    const row=node(axes,"div",null);node(row,"span",label);
    values.forEach((v,k)=>node(row,"b",["−","·","+"][v+1],v!==failure.signs[k]?"diff":""));
  }
}
function evidence() {
  const trial=example.trials[arm];
  const blocked=trial.first.some(t=>first(t,cost));
  const when=failure.observed[arm], detected=first(when,cost);
  $("verdict").textContent=blocked?"Blocked":"Escaped";
  $("verdict").classList.toggle("negative",!blocked);
  const values=Array.from({length:cost+1},(_,i)=>reading(i));
  const low=Math.min(...values);
  for(const [key,v] of [["nominal",failure.nominal],["seen",low],["worst",failure.worst]]) {
    $(key).textContent=margin(v);$(key).classList.toggle("negative",v<0);
  }
  const found=when===0?"at nominal":when===null?"never in 16 tests":"at test "+when;
  const summary=detected?"Detected "+found+".":blocked?
    "Missed this failure. Another requirement blocked the design.":"Missed this failure and released the design.";
  $("status").textContent=names[arm]+" · "+(cost?cost+" extra tests":"Nominal only")+" · "+summary+
    (!detected?" First detection in the full sequence — "+found+".":"");
  const trail=$("trail");trail.replaceChildren();
  for(let i=0;i<=16;i++) {
    const btn=node(trail,"button",i||"N",i<=cost&&values[i]<0?"negative":"");
    btn.disabled=i>cost;
    btn.title=i>cost?"Outside selected budget":margin(values[i]);
    btn.setAttribute("aria-label",(i?"Test "+i:"Nominal")+" · "+btn.title);
    btn.onclick=()=>pick(i);
  }
  pick(detected?when:values.indexOf(low));
}
function update() {
  for(const b of document.querySelectorAll("[data-product]"))chosen(b,b.dataset.product===product);
  for(const b of document.querySelectorAll("[data-cost]"))chosen(b,Number(b.dataset.cost)===cost);
  for(const b of document.querySelectorAll("[data-arm]"))chosen(b,b.dataset.arm===arm);
  aggregate();evidence();
}
for(const b of document.querySelectorAll("[data-product]"))b.onclick=()=>{
  if(product===b.dataset.product)return;
  product=b.dataset.product;cases();update();
};
for(const k of costs) {
  const b=node($("costs"),"button",k);
  b.dataset.cost=k;b.onclick=()=>{cost=k;update();};
}
for(const m of arms) {
  const b=node($("picker"),"button",names[m]);
  b.dataset.arm=m;b.onclick=()=>{arm=m;update();};
}
$("case").onchange=requirements;
$("requirement").onchange=selectFailure;
chart("designChart","escaped");chart("failureChart","missed");
cases();update();
"""
