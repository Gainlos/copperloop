"""Offline replay of measured candidates, endpoint results, and local KiCad handoffs."""

import base64
import hashlib
import json
import math
import re

from ..transferlab.contract import need
from . import service

CENTER = (0,) * 9
FIXED = tuple(service.agent.tests.pairs(9))
PADS = service.cases.hub.FITTED


def _parts(case, values):
    need(
        len(case["refs"]) == len(values) and all(type(v) is int and v > 0 for v in values),
        "selection",
    )
    if case["key"].startswith("B"):
        need(sum(a != b for a, b in zip(values, PADS, strict=True)) <= 2, "dock authorization")
    return tuple(values)


def _margins(case, values):
    need(
        len(values) == len(case["labels"]) and all(math.isfinite(x) for x in values),
        "margin vector",
    )
    return [i for i, v in enumerate(values) if v < 0]


def _replay(case, arm, method):
    """Distinguish a scheduled retest from incidental repetition in the fixed arm."""
    steps = method["steps"]
    need(0 < len(steps) <= service.BUDGET, "test budget")
    recent = []
    earliest = {}
    previous = None
    rejected = False
    tried = set()
    schedule = ()
    prefix = []
    count = 0
    notes = []
    for i, step in enumerate(steps, 1):
        parts = _parts(case, step["parts"])
        point = tuple(step["point"])
        need(len(point) == 9 and all(type(x) is int and x in (-1, 0, 1) for x in point), "axes")
        failed = _margins(case, step["margins"])
        need(failed == step["failed"], "negative margins")
        source = None
        if point == CENTER:
            need(
                parts not in tried and (rejected if i > 1 else list(parts) == case["initial"]),
                "new candidate",
            )
            tried.add(parts)
            previous = parts
            prefix = recent[:2] if arm == "reuse8" else []
            schedule = tuple(dict.fromkeys([*prefix, *FIXED]))[: service.agent.DEPTH[arm]]
            count = 0
        else:
            need(
                not rejected
                and parts == previous
                and count < len(schedule)
                and point == schedule[count],
                "probe history",
            )
            count += 1
            if point in prefix:
                source = earliest[point]
            if failed:
                if point in recent:
                    recent.remove(point)
                recent.insert(0, point)
                earliest.setdefault(point, i)
        rejected = bool(failed)
        notes.append(dict(candidate=len(tried), probe=count, source=source))
    if method["output"] is None:
        need(
            method["status"] in ("unresolved", "no_solution")
            and method["final"] is method["hash"] is None
            and len(steps) == service.BUDGET
            and (rejected or count < len(schedule)),
            "review",
        )
    else:
        output = _parts(case, method["output"])
        need(
            not rejected
            and output == previous
            and count == len(schedule)
            and isinstance(method["hash"], str)
            and re.fullmatch("[0-9a-f]{64}", method["hash"]),
            "handoff",
        )
        bad = _margins(case, method["final"])
        expected = (
            "escape" if bad else "retained" if list(output) == case["initial"] else "repaired"
        )
        need(method["status"] == expected, "outcome")
    return notes


def _annotate(case):
    need(set(case["methods"]) == set(service.METHODS), "arm coverage")
    lever = case["key"].startswith("L")
    need(
        len(case["axes"]) == 9
        and len(case["refs"]) == (3 if lever else 6)
        and len(case["labels"]) == (10 if lever else 8),
        "case dimensions",
    )
    notes = {arm: _replay(case, arm, case["methods"][arm]) for arm in service.METHODS}
    return dict(**case, notes=notes)


def _hash(text):
    return base64.b64encode(hashlib.sha256(text.encode()).digest()).decode()


def content(cases: list[dict]) -> str:
    """Render the selected cases without requiring external scripts, fonts or files at runtime."""
    need(tuple(c["key"] for c in cases) == service.KEYS, "case selection")
    data = dict(
        cases=[_annotate(c) for c in cases],
        fitted=PADS,
        methods=service.METHODS,
        budget=service.BUDGET,
    )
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
        "<title>Repair replay · CopperLoop</title>"
        f"<style>{_CSS}</style></head><body>{_HTML}<script>{js}</script></body></html>"
    )


_HTML = """
<header>
 <div class="brand"><svg width="29" height="29" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.8" aria-hidden="true"><path d="M26 9V4H11L4 11V28H20L27 21V15H15L11 19"/><circle cx="10" cy="20" r="2.3"/><circle cx="26" cy="10" r="2.3"/></svg>CopperLoop</div>
 <span class="eyebrow">MCP REPAIR LAB</span>
</header>
<main>
 <section class="intro">
  <div><h1>From failed test to repair</h1>
   <p>Three isolated MCP runs on the same project. Each has 28 measurements to keep, replace or request review.</p>
  </div>
  <label>Work order<select id="case"></select></label>
 </section>
 <section class="timeline">
  <div class="heading">
   <h2>Measurement history</h2>
   <div class="legend"><span>Pass</span><span>Fail</span><span>Reused point</span></div>
  </div>
  <div id="runs"></div>
  <p>Pick any numbered test. Outlines link matching parts and settings across methods. The outcome at right reflects the full run.</p>
 </section>
 <section class="why" aria-live="polite">
  <div class="number" id="shift"></div>
  <div><h2 id="finding"></h2><p id="evidence"></p></div>
 </section>
 <section class="review">
  <div class="heading">
   <div><span class="eyebrow" id="current"></span><h2 id="candidate"></h2></div>
   <div class="controls">
    <button id="previous" aria-label="Previous measurement">←</button>
    <button id="first">First fail</button><button id="repeat">First reuse</button>
    <button id="last">Last test</button>
    <button id="next" aria-label="Next measurement">→</button>
   </div>
  </div>
  <div id="axes"></div>
  <p class="small">Each test uses nine settings. − and + select the lower and upper bounds. A dot means nominal.</p>
  <div class="pair">
   <article>
    <h3>Resistor choices · Ω</h3>
    <table id="parts"></table>
    <p id="edits"></p>
   </article>
   <article>
    <h3>Requirement margins</h3>
    <table id="margins"></table>
    <p>Negative values fail. The last column reports each requirement’s minimum over 512 endpoints on the delivered design.</p>
   </article>
  </div>
  <div class="handoff">
   <div><span class="eyebrow">FINAL HANDOFF</span><h2 id="status"></h2></div>
   <div><p id="explain"></p><code id="receipt"></code></div>
  </div>
 </section>
 <footer>
  <div><h3>Measurement policy</h3><p>Every candidate starts at nominal. Fixed adds up to eight ordered stress points. Reuse first tries up to two recent failing stress points within those same eight. Each method moves on at the first failure.</p></div>
  <div><h3>Delivery boundary</h3><p>The client chooses stock levels via MCP. The host saves a KiCad project on submission and reads back the fitted parts. A review request produces no output project. Only resistor substitutions are in scope.</p></div>
  <div><h3>Local simulation</h3><p>Eight known development cases were selected after the results were seen. They cannot estimate success on new products. No model calls or hardware tests. KiCad 10 retains known mechanical issues on the dock.</p></div>
 </footer>
</main>
"""

_CSS = """
:root{font:15px/1.46 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif;--mono:ui-monospace,Menlo,monospace;--teal:#04695c;--gray:#506765;--line:#d7dfd9;--orange:#a84418;color:#142f31;background:#f4f5ef;font-variant-numeric:tabular-nums}
*{box-sizing:border-box}
body,p,h1,h2,h3{margin:0}
main,header{max-width:1330px;padding:0 clamp(14px,4vw,56px);margin:auto}
header,.brand,.intro,.heading,.legend,.controls,.why,.handoff{display:flex;align-items:center;gap:14px}
header,.intro,.heading{justify-content:space-between}
header{border-bottom:1px solid var(--line);padding-block:19px}
.brand{gap:9px;font-weight:720;letter-spacing:-.75px;font-size:19px}
.brand svg{color:#00816b}
.eyebrow,label{font:600 11px/1.4 var(--mono);color:var(--teal);letter-spacing:1.1px;text-transform:uppercase}
.intro{margin:27px 0 22px;flex-wrap:wrap}
h1{font-size:clamp(28px,3.35vw,44px);line-height:1.12;letter-spacing:-.05em;font-weight:625}
h2{font-weight:620;letter-spacing:-.035em;font-size:clamp(20px,2vw,26px);line-height:1.2}
h3{font-size:17px;font-weight:630;letter-spacing:-.02em}
p{color:var(--gray);font-size:14px;margin-top:8px}
button,select{cursor:pointer;border:0;background:none;font:inherit;font-weight:550;color:inherit;border-radius:7px;line-height:1.2}
button{padding:10px 13px}
button:hover{background:#d5e9df}
button:focus-visible,select:focus-visible{outline:3px solid #da8126;outline-offset:-2px}
button:disabled{opacity:.45;cursor:default}
select{display:block;background:white;border:1px solid var(--line);color:#132d2f;font:600 15px var(--mono);margin-top:5px;padding:11px 19px 11px 12px;min-width:212px}
.timeline,.why,.review{padding:clamp(16px,2vw,28px);border-radius:16px}
.timeline{background:#102b30;color:#f8f9f4}
.heading,.legend{flex-wrap:wrap}
.legend{font-size:12px;color:#d4e3df;gap:17px}
.legend span:before{display:inline-block;content:"";height:10px;width:10px;background:#a9dfc7;border-radius:3px;margin-right:7px}
.legend span:nth-child(2):before{background:#ffac85}
.legend span:nth-child(3):before{background:#244747;border:2px solid #ffdf7b;box-sizing:border-box}
#runs{margin-top:13px}
.session{display:grid;grid-template-columns:112px minmax(0,1fr) 134px;gap:13px;align-items:center;padding-block:12px;border-top:1px solid #ffffff21}
.session:first-child{border:0}
.session .name{text-align:left;display:flex;flex-direction:column;align-items:flex-start;gap:6px;padding:8px}
.session .name:hover{background:#26474a}
.session .name[aria-pressed=true]{background:#2a5253}
.name span{font-size:12px;font-weight:450;color:#c1d6d1}
.track{display:grid;grid-template-columns:repeat(28,minmax(0,1fr));gap:4px}
.track button,.unused{padding:0;height:35px;min-width:0;background:#a9dfc7;color:#12352e;border-radius:5px;font:600 12px var(--mono);position:relative}
.unused{background:#203e42}
.track .failed{background:#ffac85;color:#522011}
.track .used:after{position:absolute;content:"";left:50%;bottom:-6px;transform:translateX(-50%);width:56%;height:3px;background:#ffdf7b;border-radius:2px}
.track .match{outline:2px solid #d6f6eb;outline-offset:1px}
.track button[aria-pressed=true]{background:white;outline:2px solid #ffdf7b;outline-offset:1px}
.track button:hover{filter:brightness(1.15);transform:translateY(-2px)}
.result{text-align:right;color:#a9dfc7;font-size:14px;font-weight:600}
.result.reviewed{color:#ffdf9b}.result.failed{color:#ffac85}
.result small{display:block;font-size:12px;color:#bfd3d0;font-weight:410}
.timeline p{color:#bfd3d0;font-size:13px;margin-top:10px}
.why{background:#e3f0e7;color:#11594d;margin:15px 0;gap:20px}
.why p{color:#355d55;margin-top:5px}
.number{padding-right:20px;border-right:1px solid #b7d6c6;min-width:104px;font-size:32px;font-weight:620;letter-spacing:-1px;text-align:center;line-height:1.05}
.number span{display:block;margin-top:6px;font:600 11px/1.35 var(--mono);letter-spacing:.3px;text-transform:uppercase;white-space:nowrap}
.why h2{font-size:clamp(19px,1.8vw,24px)}
.review{background:white;border:1px solid var(--line)}
.review h2{margin-top:4px}
.controls{background:#eff2ed;border-radius:9px;gap:1px;padding:4px;flex-wrap:wrap}
.controls button{font-size:13px;padding:9px 11px;min-height:34px}
.controls button:first-child,.controls button:last-child{font-size:19px;padding-block:5px}
#axes{display:grid;grid-template-columns:repeat(9,minmax(0,1fr));gap:6px;margin:19px 0 3px}
.axis{display:flex;flex-direction:column;align-items:center;justify-content:space-between;gap:3px;background:#f4f6f2;font-size:12px;color:var(--gray);padding:9px 4px 6px;border-radius:8px;text-transform:capitalize;min-width:0}
.axis b{font:600 18px var(--mono);color:var(--teal)}
.small,.pair p,.handoff p,footer p{font-size:13px;line-height:1.55}
.pair,footer{display:grid;gap:clamp(20px,3vw,46px)}
.pair{grid-template-columns:1fr 1fr;margin:24px 0}
article{min-width:0}
table{width:100%;border-collapse:collapse;margin:10px 0 12px;text-align:right}
th,td{border-bottom:1px solid #e5eae4;padding:8px 7px}
th,td:first-child{font-size:13px;color:var(--gray);font-weight:450}
th:first-child,td:first-child{text-align:left;padding-left:0}
td{font:13px var(--mono)}
td.changed{font-weight:650;color:var(--teal);background:#e9f4ed}
td.negative{font-weight:650;color:var(--orange);background:#fff0e6}
.handoff{border-top:1px solid var(--line);padding-top:22px;gap:6%;align-items:flex-start}
.handoff>div:first-child{min-width:184px}
.handoff>div:last-child{min-width:0}
.handoff p{margin-top:0}
#receipt{display:block;overflow-wrap:anywhere;font:12px/1.55 var(--mono);color:#48625e;margin-top:8px}
footer{grid-template-columns:repeat(3,1fr);margin:26px 2px 45px}
footer h3{font-size:15px}
@media(max-width:1070px){
.track{grid-template-columns:repeat(14,minmax(0,1fr));row-gap:9px}
.track button,.unused{height:28px}.session{padding-block:14px}
.pair{gap:19px}th,td{padding-inline:5px}
}
@media(max-width:860px){
.session{grid-template-columns:92px minmax(0,1fr) 108px;gap:9px}
.track{column-gap:3px}.track button{font-size:11px}
.session .name{padding-left:5px}.result{font-size:13px}
.axis{font-size:11px;text-align:center}
.pair,footer{grid-template-columns:1fr;gap:20px}
}
@media(max-width:720px){
.session{grid-template-columns:1fr 1fr;gap:7px;padding:10px 0 12px}
.session .name{flex-direction:row;align-items:baseline;gap:9px;padding:7px;width:fit-content}
.track{grid-column:1/-1;grid-row:2}
.result{grid-column:2;grid-row:1}
.result small{display:inline;margin-left:7px}
#axes{grid-template-columns:repeat(3,minmax(0,1fr))}
.axis{flex-direction:row;padding:6px 10px;font-size:12px}
.handoff{flex-direction:column;gap:9px}
}
@media(max-width:500px){
main{padding-inline:10px}.intro{margin:18px 4px 15px;gap:10px}
.intro p{font-size:13px}.timeline,.review{padding:15px 12px}.timeline p{font-size:12px}
.heading{gap:9px}.legend{gap:12px}.legend span:before{margin-right:5px}
.track button,.unused{border-radius:4px;height:29px}.track button{font-size:10px}
.why{padding:16px 13px;gap:13px;align-items:flex-start}
.why p{font-size:13px}.number{padding-right:11px;font-size:24px;min-width:60px}.number span{white-space:normal;font-size:10px}
.axis{padding-inline:6px;font-size:11px}
.controls{width:100%;justify-content:space-between;padding:3px}
.controls button{padding-inline:7px;font-size:12px}
th,td,td:first-child{font-size:12px;padding-inline:4px}
td:first-child,th:first-child{overflow-wrap:anywhere}
}
@media(max-width:375px){
.track{grid-template-columns:repeat(7,minmax(0,1fr))}
.controls button{font-size:11px;padding-inline:4px}.controls button:first-child,.controls button:last-child{font-size:16px}
td,td:first-child,th{font-size:11px;padding-inline:2px}
.result small{display:block}.session .name{font-size:13px}.name span{font-size:11px}
}
"""
_JS = r"""
const $=id=>document.getElementById(id);
const {cases,methods,budget,fitted}=data;
const names={nominal:"Nominal",screen8:"Fixed",reuse8:"Reuse"};
const outcomes={retained:"Retained",repaired:"Repaired",escape:"Escaped",unresolved:"Review",no_solution:"No solution"};
const equal=(a,b)=>a.length===b.length&&a.every((v,i)=>v===b[i]);
const same=(a,b)=>equal(a.parts,b.parts)&&equal(a.point,b.point);
const pretty=s=>s.replaceAll("_"," ");
const number=x=>x.toLocaleString("en-US");
const changed=(a,b)=>a.reduce((n,v,i)=>n+Number(v!==b[i]),0);
const count=(n,word)=>n+" "+word+(n===1?"":"s");
const pad=n=>String(n).padStart(2,"0");
const pressed=(el,yes)=>el.setAttribute("aria-pressed",String(yes));
let job,arm="reuse8",index=0;
function node(root,tag,value,css) {
  const el=document.createElement(tag);
  if(value!==null) el.textContent=value;
  if(css) el.className=css;
  root.append(el);return el;
}
function row(table,cells,header=false) {
  const r=node(table,"tr",null);
  for(const cell of cells) node(r,header?"th":"td",cell);
  return r;
}
function steps(key) {return job.methods[key].steps;}
function failures(s) {return s.failed.map(i=>pretty(job.labels[i])).join(", ");}
function firstTest(key) {return steps(key).findIndex(s=>s.failed.length);}
function firstReuse() {return job.notes.reuse8.findIndex(n=>n.source!==null);}
function select(key,i) {arm=key;index=i;update();}
function switchTo(key) {
  const target=steps(key).findIndex(x=>same(x,steps(arm)[index]));
  if(target>=0)select(key,target);
  else select(key,steps(key).length-1);
}
function setup() {
  job=cases.find(c=>c.key===$("case").value);
  $("runs").replaceChildren();
  for(const key of methods) {
    const m=job.methods[key];
    const line=node($("runs"),"div",null,"session");
    const button=node(line,"button",names[key],"name");
    button.dataset.arm=key;
    node(button,"span",m.steps.length+" / "+budget);
    button.onclick=()=>switchTo(key);
    const bar=node(line,"div",null,"track");
    for(let i=0;i<budget;i++) {
      if(i>=m.steps.length) {node(bar,"span",null,"unused");continue;}
      const s=m.steps[i], note=job.notes[key][i];
      const b=node(bar,"button",i+1);
      b.dataset.sequence=key;b.dataset.step=i+1;
      b.classList.toggle("failed",s.failed.length>0);
      b.classList.toggle("used",note.source!==null);
      b.title=names[key]+" · Test "+(i+1)+" · Candidate "+note.candidate+" · "+
        (note.probe?"Stress "+note.probe:"Nominal")+
        (note.source?" · Reused from #"+note.source:"")+" · "+(s.failed.length?"Failed "+failures(s):"Passed");
      b.setAttribute("aria-label",b.title);
      b.onclick=()=>select(key,i);
    }
    const result=node(line,"div",outcomes[m.status],"result");
    result.dataset.outcome=key;
    result.classList.toggle("failed",m.status==="escape");
    result.classList.toggle("reviewed",!m.output);
    node(result,"small",m.output?count(changed(job.initial,m.output),"change"):"No output");
  }
  select("reuse8",firstReuse()<0?steps("reuse8").length-1:firstReuse());
}
function update() {
  const method=job.methods[arm],s=method.steps[index],n=job.notes[arm][index];
  for(const b of document.querySelectorAll("[data-arm]"))pressed(b,b.dataset.arm===arm);
  for(const b of document.querySelectorAll("[data-step]")) {
    const key=b.dataset.sequence,i=Number(b.dataset.step)-1;
    pressed(b,key===arm&&i===index);
    b.classList.toggle("match",key!==arm&&same(s,steps(key)[i]));
  }
  $("previous").disabled=index===0;
  $("next").disabled=index===method.steps.length-1;
  $("first").disabled=firstTest(arm)<0;
  $("repeat").disabled=firstReuse()<0;
  $("last").disabled=index===method.steps.length-1;
  $("current").textContent=names[arm]+"  /  Test "+pad(index+1)+" of "+pad(method.steps.length)+"  /  Candidate "+pad(n.candidate);
  $("candidate").textContent=(n.probe?"Stress point "+n.probe+" of 8":"Nominal reading")+" · "+
    (s.failed.length?"Failed "+failures(s):"Passed");
  $("axes").replaceChildren();
  job.axes.forEach((label,i)=>{
    const e=node($("axes"),"div",pretty(label),"axis");
    node(e,"b",["−","·","+"][s.point[i]+1]);
  });
  explain(s,n,method);
  parts(s,method);
  margins(s,method);
  handoff(method);
}
function explain(s,n,m) {
  const reused=steps("reuse8").findIndex(t=>same(t,s));
  const fixed=steps("screen8").findIndex(t=>same(t,s));
  const source=job.notes.reuse8[reused]?.source;
  const later=job.notes.reuse8.flatMap((t,i)=>t.source===reused+1?["#"+(i+1)]:[]);
  const last=index===m.steps.length-1;
  let main="#"+(index+1),label="Test",title,detail;
  if(source && arm!=="nominal") {
    const diff=fixed-reused;
    if(diff>0) {main=diff;label=diff===1?"Test earlier":"Tests earlier";}
    title="Reuse revisits the failure from #"+source;
    detail="At #"+(reused+1)+", the same nine settings "+
      (s.failed.length?"reject another candidate on "+failures(s):"pass on a different candidate")+
      ". "+(fixed<0?"Fixed never tests this combination.":"Fixed reaches the same parts and settings at #"+(fixed+1)+".");
  } else if(later.length && arm!=="nominal") {
    title="A failing stress point becomes a reusable test";
    detail="Reuse first observes this failure at #"+(reused+1)+" and tests the same settings on different candidates at "+later.join(" and ")+".";
  } else if(last && !m.output) {
    title=m.status==="no_solution"?"No permitted selection passes the endpoint check":"The measurement budget runs out";
    detail=s.failed.length?"The last candidate failed. The program requests review without a project.":
      "The final candidate passed "+n.probe+" of 8 stress tests. The program requests review without submitting it.";
    if(arm==="screen8" && job.methods.reuse8.output && equal(s.parts,job.methods.reuse8.output))
      detail+=" Reuse submits those parts after "+steps("reuse8").length+" tests.";
  } else if(last && m.output) {
    title=m.status==="escape"?"The submitted design fails the endpoint check":
      (m.status==="retained"?"The input passes without replacement":"The replacement passes the endpoint check");
    detail=names[arm]+" submits candidate "+n.candidate+" after "+count(m.steps.length,"test")+". ";
    if(arm==="reuse8"&&!job.methods.screen8.output)
      detail+="Fixed uses all "+budget+" tests and requests review.";
    else detail+="The host saves the project for independent readback.";
  } else if(s.failed.length) {
    title="Candidate "+n.candidate+" fails on "+failures(s);
    detail="The program stops measuring this selection and moves to a different set of resistor values.";
  } else {
    title=n.probe?"This stress point passes":"The nominal setting passes";
    detail="The next measurement tests the same parts under a new setting. Passing one point does not certify the full design.";
  }
  $("shift").textContent=main;
  node($("shift"),"span",label);
  $("finding").textContent=title;$("evidence").textContent=detail;
}
function parts(s,m) {
  const table=$("parts");
  table.replaceChildren();
  row(table,["Ref","Input","Test "+(index+1),"Output"],true);
  job.refs.forEach((ref,i)=>{
    const r=row(table,[ref,number(job.initial[i]),number(s.parts[i]),m.output?number(m.output[i]):"—"]);
    if(s.parts[i]!==job.initial[i])r.children[2].className="changed";
    if(m.output&&m.output[i]!==job.initial[i])r.children[3].className="changed";
  });
  let txt="Test "+(index+1)+" differs from input at "+count(changed(job.initial,s.parts),"position")+".";
  if(job.key.startsWith("B")) {
    txt+=" The two-change limit compares against the factory build, where this candidate differs at "+
      count(changed(fitted,s.parts),"position")+".";
    if(m.output)txt+=" The output changes "+changed(fitted,m.output)+" of 2 allowed positions.";
  }
  $("edits").textContent=txt;
}
function margins(s,m) {
  const table=$("margins");
  table.replaceChildren();
  row(table,["Check","Unit","Test "+(index+1),"Worst"],true);
  job.labels.forEach((label,i)=>{
    const unit=job.key.startsWith("B")?(i<5?"mV":"µA"):i===7?"µA":i===9?"mW":"mV";
    const r=row(table,[pretty(label),unit,s.margins[i].toFixed(6),m.final?m.final[i].toFixed(6):"—"]);
    if(s.margins[i]<0)r.children[2].className="negative";
    if(m.final&&m.final[i]<0)r.children[3].className="negative";
  });
}
function handoff(m) {
  $("status").textContent=names[arm]+" · "+outcomes[m.status];
  let text;
  if(m.output) {
    const failed=job.labels.filter((_,i)=>m.final[i]<0).map(pretty);
    text=failed.length?"The submitted project misses "+failed.join(", ")+" in the endpoint check.":
      "All endpoint margins are nonnegative for the delivered parts.";
    text+=" "+count(changed(job.initial,m.output),"change")+" relative to the input project.";
  } else text=m.status==="no_solution"?
    "Review requested. Independent enumeration finds no passing selection within the permitted changes.":
    "Review requested. Independent enumeration finds a passing selection, but this run did not submit one.";
  $("explain").textContent=text;
  $("receipt").textContent=m.hash?"Project index · SHA-256 · "+m.hash:"No project delivered";
}
for(const c of cases)node($("case"),"option",(c.key.startsWith("B")?"DW-HUB":"VP-AUX")+"  /  "+c.key).value=c.key;
$("previous").onclick=()=>select(arm,index-1);
$("next").onclick=()=>select(arm,index+1);
$("first").onclick=()=>select(arm,firstTest(arm));
$("repeat").onclick=()=>select("reuse8",firstReuse());
$("last").onclick=()=>select(arm,steps(arm).length-1);
$("case").onchange=setup;
$("case").value="B05.512";
setup();
"""
