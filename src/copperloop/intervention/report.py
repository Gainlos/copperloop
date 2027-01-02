"""Self-contained review of the matched first drafts. No external data or scripts."""

from pathlib import Path

from ..blind.workorder import canonical

PAGE = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<title>CopperLoop · 工程修订对照</title>
<style>
:root{--ink:#192f35;--quiet:#526870;--jade:#086657;--rust:#984218;--rule:#cddbd9;background:#f5f7f4;color:var(--ink);font:16px/1.6 system-ui,sans-serif}
*{box-sizing:border-box}body{margin:auto;max-width:1160px;padding:32px 5vw 48px}
header,.sub,.stat,.bar,.metrics,nav,.cols{display:flex;align-items:center;gap:16px}
header{justify-content:space-between;border-bottom:1px solid var(--rule);padding-bottom:12px;letter-spacing:.02em}
mark{background:#dceee7;color:#075b4d;padding:3px 10px;border-radius:4px;font-size:13px}
h1{font-size:clamp(1.8em,4vw,2.6em);line-height:1.3;margin:32px 0 8px;letter-spacing:-.03em}
p{margin:6px 0}small,footer,.muted{color:var(--quiet)}.metrics{margin:26px 0;align-items:stretch}
article,section{border:1px solid var(--rule);background:white;border-radius:10px;min-width:0;overflow-wrap:anywhere}
article{flex:1;padding:20px}article:last-child{border-color:var(--jade);box-shadow:0 2px 0 var(--jade)}
article>strong{font-size:1.12rem} .stat{justify-content:space-between;font-size:.9em;margin-top:12px;gap:4px}.stat b{font-size:1.3em;font-variant-numeric:tabular-nums}
.bar{height:6px;border-radius:2px;background:#dfe7e5;overflow:hidden}.bar span{background:var(--jade);height:100%}.bar.second span{background:#36669d}
nav{flex-wrap:wrap;gap:8px;padding:12px 0}button{font:inherit;font-size:.92rem;padding:7px 13px;border-radius:6px;border:1px solid var(--rule);color:inherit;background:white;cursor:pointer}
button:hover{border-color:var(--jade)}button[aria-pressed=true]{background:var(--ink);border-color:var(--ink);color:white}
button:focus-visible,summary:focus-visible{outline:3px solid #bf6300;outline-offset:3px}
.cols{align-items:flex-start}.picker{display:grid;align-content:start;gap:5px;width:30%;min-width:206px;max-height:535px;overflow:auto;padding:5px}
.picker button{text-align:left}section{flex:1;padding:22px}h2{margin:0 0 10px;font-size:1.35rem}h3{margin:20px 0 4px;font-size:1rem}summary{cursor:pointer}
table{border-collapse:collapse;width:100%;font-size:.92rem;text-align:left;margin:16px 0;table-layout:fixed}
td,th{padding:9px 6px;border-bottom:1px solid var(--rule)}th{font-weight:500;color:var(--quiet);font-size:.9em}
code,pre,header strong{font:600 .88em/1.5 ui-monospace,monospace;overflow-wrap:anywhere}pre{background:#f2f5f3;white-space:pre-wrap;padding:12px;font-weight:400}
.good{color:var(--jade)}.bad{color:var(--rust)}.tag{color:var(--quiet);font-size:.83rem}footer{font-size:.86rem;margin-top:26px;border-top:1px solid var(--rule);padding:16px 0}details{margin-top:18px}
@media(max-width:730px){body{padding:16px}.metrics,.cols{display:grid;grid-template-columns:100%}.metrics{gap:8px;margin:16px 0}
article{padding:12px 16px;display:grid;grid-template-columns:1fr 1fr;gap:6px 12px}article>strong,article>.muted{grid-column:1/-1}
.stat{margin:0;flex-wrap:wrap}.picker{width:100%;max-height:154px;grid-template-columns:1fr 1fr}.picker button{padding:7px;font-size:13px}
section{padding:14px}td,th{padding:8px 2px;font-size:13px}header{gap:4px}mark{font-size:11px}nav{gap:5px}nav button{padding:6px 9px} }
</style>
<header><strong>◉ CopperLoop / 1.4</strong><mark>公开开发集 · 脚本对照</mark></header>
<main><h1>修好问题，能否保留原稿？</h1>
<p class="muted">对同一份首稿，比较原样交付、整份替换和局部修订。独立验收使用 KiCad 与 ngspice。</p>
<nav id="filters" aria-label="筛选工单"></nav>
<div id="metrics" class="metrics" aria-live="polite"></div>
<p class="muted">蓝条统计功能通过且保留原稿偏好的数量。供电工单检查原有走线，替代件工单检查清单行序和换行格式。</p>
<h3>逐稿复核</h3><div class="cols"><div id="picker" class="picker" role="group" aria-label="选择首稿"></div>
<section id="detail" aria-live="polite"></section></div></main>
<footer>两项公开工单，各有四份原始草稿和四份新增样例。样例共享工程，不能当成独立产品。审批由实验脚本执行。数据来自封存的交付物与测量记录，本页不重新运行仿真或模型。</footer>
<script type="application/json" id="data">__DATA__</script><script>
const rows=JSON.parse(document.getElementById('data').textContent);
const modes={original:'原样交付',replace:'整份替换',local:'局部修订'};
const names={P01:'供电扩展',K01:'替代件清单',unchanged:'未修改',undersized:'支路参数不足',open:'地线断开',complete:'完整首稿',reversed:'L02 反接',shortage:'L01 缺货',bend:'保留绕线',capacitor:'绕线与电容',missing:'绕线与断连',two_gaps:'两处缺线',format:'保留清单行序',first_lot:'L01 反接',last_lot:'L03 反接',both_lots:'两批反接'};
const actions={adopted:'采纳',blocked:'未采纳',manual:'转人工',original:'保留',unchanged:'无需改动'};
function el(parent,tag,text,cls){const x=document.createElement(tag);if(text!=null)x.textContent=text;if(cls)x.className=cls;parent.appendChild(x);return x}
function choice(parent,name,onClick){let x=el(parent,'button',name);x.onclick=()=>{for(const item of parent.children)item.setAttribute('aria-pressed',item===x);onClick()};return x}
function metric(root,label,n,total,cls){let wrap=el(root,'div');let bar=el(wrap,'div',null,'stat');el(bar,'span',label);el(bar,'b',n+' / '+total);el(el(wrap,'div',null,'bar '+cls),'span').style.width=(100*n/total)+'%'}
function verdict(b){return b===null?'未决':b?'通过':'未通过'}
function display(r){const d=document.getElementById('detail');d.replaceChildren();
el(d,'div',r.task+' · '+names[r.task]+' / '+(r.stratum==='legacy'?'原始草稿':'新增样例'),'tag');
el(d,'h2',names[r.draft]);let t=el(d,'table');let head=el(el(t,'thead'),'tr');
for(const label of ['方案','操作','独立验收','保留偏好'])el(head,'th',label);
let body=el(t,'tbody');for(const [key,label] of Object.entries(modes)){
let a=r.arms[key],tr=el(body,'tr');el(tr,'td',label);el(tr,'td',actions[a.decision]);el(tr,'td',verdict(a.passed),a.passed?'good':'bad');el(tr,'td',a.effect===null?'未决':a.effect.retained?'是':'否',a.effect?.retained?'good':'bad')}
el(d,'h3','首稿诊断');el(d,'p',r.issues.join(' · ')||'公开检查通过','muted');
el(d,'h3','局部修订记录');if(!r.changes.length)el(d,'p',actions[r.arms.local.decision]+' · '+r.reason);
for(const c of r.changes)el(d,'p',c.path+'   '+(c.before??'新增')+' → '+(typeof c.after==='object'?JSON.stringify(c.after):c.after));
if(r.arms.local.restore_seconds!==null)el(d,'p','回滚已核对，原稿字节一致。','good');
el(d,'small','诊断与生成 '+r.local_seconds+' 秒 · 候选复检 '+r.cost.candidate_checks+' 次');
let more=el(d,'details');el(more,'summary','查看交付指纹、终评失败项与耗时');el(more,'pre',JSON.stringify(r,null,2))}
function show(set){const cards=document.getElementById('metrics');cards.replaceChildren();
for(const [key,label] of Object.entries(modes)){let card=el(cards,'article');el(card,'strong',label);
const picks=set.map(r=>r.arms[key]);metric(card,'功能通过',picks.filter(a=>a.passed).length,set.length,'');
metric(card,'通过且保留',picks.filter(a=>a.strict_passed).length,set.length,'second');
const fixed=set.filter(r=>r.arms.original.passed===false&&r.arms[key].passed===true).length;
el(card,'span','修复 '+fixed+' · 转人工 '+picks.filter(a=>a.decision==='manual').length+' · 未决 '+picks.filter(a=>a.passed===null).length,'muted')}
const list=document.getElementById('picker');list.replaceChildren();
for(const r of set)choice(list,r.task+'  '+names[r.draft],()=>display(r));list.firstChild.click();list.scrollTop=0}
const filters=document.getElementById('filters');
for(const [name,set] of [['全部首稿',rows],['供电扩展',rows.filter(r=>r.task==='P01')],['替代件清单',rows.filter(r=>r.task==='K01')],['新增样例',rows.filter(r=>r.stratum==='stress')]])choice(filters,name,()=>show(set));
filters.firstChild.click();
</script></html>"""


def render(data, out: Path):
    encoded = (
        canonical(data["rows"])
        .decode()
        .replace("<", "\\u003c")
        .replace(">", "\\u003e")
        .replace("&", "\\u0026")
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("x", encoding="utf-8") as stream:
        stream.write(PAGE.replace("__DATA__", encoded))
