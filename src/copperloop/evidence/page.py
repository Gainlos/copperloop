"""Offline, local-only viewer of frozen historical model runs and development checks."""

import json

CSS = """
*{box-sizing:border-box}
:root{--paper:#f5f5ef;--ink:#172e35;--green:#007663;--soft:#edf5ee;--gray:#536971;--line:#d8e0df;--rust:#b4481e;--blue:#38569b}
body{margin:0;color:var(--ink);background:var(--paper);font:15px/1.6 system-ui,"PingFang SC","Microsoft YaHei",sans-serif;font-variant-numeric:tabular-nums}
header,main{max-width:1216px;padding:0 32px;margin:auto}
header,.row,nav,.tabs,.legend{display:flex;align-items:center;gap:9px;flex-wrap:wrap}
header,.row{justify-content:space-between}
header{padding-block:20px;border-bottom:1px solid var(--line)}
.brand{font-weight:670;font-size:20px;letter-spacing:-.6px;display:inline-flex;align-items:center;gap:11px}
.logo{width:21px;height:21px;border-radius:50%;border:6px double var(--green)}
small,.muted,footer{font-size:13px;color:var(--gray)}
h1,h2,h3,p,ol,dl,dd{margin:0}
h1{font-weight:670;font-size:clamp(27px,3.1vw,38px);line-height:1.35;letter-spacing:-.65px}
h2{font-size:19px;line-height:1.4}
h3{font-size:16px}
.hero{margin:28px 0 21px}
.hero p{max-width:900px;margin-top:9px;color:var(--gray)}
button,select{border-radius:8px;border:1px solid var(--line);color:var(--ink);font:inherit;padding:7px 13px;cursor:pointer;background:#fff}
button:focus-visible,select:focus-visible{outline:3px solid #ca761f;outline-offset:2px}
button:hover,select:hover{border-color:#277970;background:#f1f7f6}
nav button{background:transparent;border:1px solid transparent;padding:5px 11px;font-size:14px}
nav button[aria-pressed=true]{background:var(--ink);color:white}
.tabs{gap:6px} .tabs button{font-size:14px;background:#fff}
.tabs button[aria-pressed=true]{color:white;background:var(--green);border-color:var(--green)}
section{padding:21px;background:white;border-radius:16px;border:1px solid var(--line);margin-bottom:14px;min-width:0}
.cards,.grid,.pairgrid{display:grid;gap:13px}
.cards{grid-template-columns:repeat(4,minmax(0,1fr));margin:16px 0}
.card{padding:17px 18px;background:white;border-radius:14px;border:1px solid var(--line)}
.card>span{font-size:14px;color:var(--gray)}
.card b{display:block;font-size:34px;line-height:1.4;font-weight:635;letter-spacing:-1px}
.card i{font-size:19px;font-style:normal;font-weight:500;letter-spacing:0;color:var(--gray)}
.bar{height:5px;background:#e6efec;border-radius:8px;margin:9px 0}
.bar div{background:var(--green);height:100%;border-radius:inherit}
.card:nth-child(3) .bar div{background:#bc743a}
.grid{grid-template-columns:minmax(0,1.23fr) minmax(0,1fr)}
.pairgrid{grid-template-columns:repeat(3,1fr);gap:20px}
.pairgrid>div{border-left:2px solid var(--line);padding-left:15px}
#info,#tech{overflow-wrap:anywhere}
.matrix{display:grid;grid-template-columns:minmax(90px,1.4fr) repeat(2,minmax(96px,1fr));gap:9px;align-items:center;margin:18px 0 16px;text-align:center}
.matrix h3{text-align:left;overflow-wrap:anywhere;font-size:14px}
.matrix .cell{display:flex;gap:5px;align-items:center;justify-content:center}
.cell button{width:31%;padding:5px 0;border:1px solid transparent;border-radius:7px;font-size:12px;font-weight:600}
.cell button[aria-pressed=true]{outline:2px solid #172e35;outline-offset:1px}
.ok{color:#026454;background:#caeee3}
.time{color:#845013;background:#ffedca}
.err{color:#9f371e;background:#ffe3d8}
.unknown{color:#343d8c;background:#e6e7ff}
.legend{font-size:12px;color:var(--gray);gap:7px 12px;margin:14px 0}
.legend i{display:inline-block;width:10px;height:10px;border-radius:2px;margin-right:5px}
.foot{font-size:13px;color:var(--gray);padding-top:13px;border-top:1px solid var(--line);margin-top:15px}
.kicker{color:var(--green);font:600 12px ui-monospace,monospace;letter-spacing:1.1px}
#info h2{margin-top:5px}
.badge{font-size:14px;font-weight:550;border-radius:6px;padding:3px 8px}
.hint{border-left:3px solid var(--green);padding:10px 12px;background:#edf6f2;font-size:14px;margin:10px 0}
dl{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:13px 0}
dt{color:var(--gray);font-size:12px}
dd{font-size:17px;font-weight:600}
ol{padding-left:21px}
li{font-size:14px;margin:5px 0}
summary{cursor:pointer;font-size:14px;font-weight:600}
details{margin-top:12px}
code{font-size:12px;word-break:break-all;color:var(--gray)}
table{border-collapse:collapse;width:100%;font-size:14px;text-align:right;margin-top:12px}
th,td{border-bottom:1px solid #e5ebe7;padding:9px 5px}
th{font-size:13px;font-weight:550;color:var(--gray)}
td:first-child,th:first-child{text-align:left;overflow-wrap:anywhere}
td b{color:var(--green)}
tr:last-child td{border-bottom:0}
#comparison h3{margin:14px 0 5px}
#comparison p,#dev p,#ext p{color:var(--gray);font-size:14px;margin-top:8px}
footer{padding:0 0 36px}
[hidden]{display:none!important}
@media(max-width:920px){.grid,.pairgrid{grid-template-columns:1fr}.grid{gap:0}.cards{grid-template-columns:1fr 1fr}.card b{font-size:28px}
main,header{padding-inline:17px}.card,section{padding:16px}header{padding-block:14px}}
@media(max-width:550px){.hero{margin:19px 0 14px}.hero p{font-size:14px}.matrix{gap:8px 5px;grid-template-columns:1fr 1.07fr 1.07fr}
.matrix h3{font-size:12px}.matrix .cell{gap:4px}.cell button{font-size:11px}.cards{gap:8px}.card{padding:11px 13px}.card b{font-size:27px}
.tabs button,nav button{font-size:13px;padding:6px 8px}nav{gap:4px}.row small{width:100%}dd{font-size:15px}
td,th{font-size:12px;padding:8px 2px}section{padding:14px}.card small{font-size:12px}.grid .row span{font-size:12px}
header,main{padding-inline:12px}}
"""

HTML = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'unsafe-inline'">
<title>CopperLoop · 交付证据</title><style>__CSS__</style>
<header><div class="brand"><i class="logo"></i>CopperLoop <small> / 交付证据</small></div>
<nav aria-label="证据类别"><button data-panel="model" aria-pressed="true">模型实测</button><button data-panel="dev">开发对照</button><button data-panel="ext">外部校准</button></nav></header>
<main><div id="model">
<div class="hero"><h1>同一道题，三次都能交付吗？</h1>
<p>4 个模型在两道共用载板的产品题上各运行 3 次。每个批次有 24 次尝试、8 个模型与工单组合。首次盲测的时限较短，与预算实验分开展示。</p></div>
<div class="row"><div id="strata" class="tabs" aria-label="实验批次"></div><small id="context"></small></div>
<div id="metrics" class="cards"></div>
<div class="grid"><section><div class="row"><h2>原始运行结果</h2><small>每格一次，按轮次从左到右</small></div>
<div class="matrix" id="matrix"></div><div class="legend" id="legend"></div><p class="foot" id="shadow"></p></section>
<section id="info" aria-live="polite"></section></div>
<section><div class="row"><h2>相同模型、工单与轮次下的变化</h2><select id="pair" aria-label="对比预算"></select></div>
<div id="comparison"></div></section>
<section><h2>总量与复核</h2><div id="accounting"></div></section>
</div>
<div id="dev" hidden></div><div id="ext" hidden></div>
<footer>离线复核 · v1.7.1　/　读取冻结档案重新计算，未运行模型、KiCad 或 ngspice。不同来源和重复次数各自计数。</footer>
</main><script>const evidence=__DATA__;</script><script>__JS__</script></html>"""

JS = """
const q=x=>document.querySelector(x), all=x=>Array.from(document.querySelectorAll(x))
const exp=evidence.experiments,dev=evidence.development
const label={initial:"首次 · 20k","20000":"20k","40000":"40k","80000":"80k"}
const batches=["initial","20000","40000","80000"]
const names={pass:["通过","ok","通过"],engine_error:["未决","unknown","原生仿真未决"],timeout:["超时","time","运行超时"],output_cap:["用尽","time","输出额度用尽"],physical_failure:["物理","err","物理检查失败"],invalid_schema:["参数","err","工具参数无效"],electrical_failure:["电气","err","电气失败"]}
const fmt=n=>n==null?"—":n.toLocaleString("en-US")
const short=k=>k.replace("MiniMax/","")
const cells=(header,rows)=>'<table><thead><tr>'+header.map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+rows.map(row=>'<tr>'+row.map(z=>'<td>'+z+'</td>').join('')+'</tr>').join('')+'</tbody></table>'
let batch="80000",choice=null
const card=(name,a,b,note)=>'<div class="card"><span>'+name+'</span><b>'+a+'<i> / '+b+'</i></b><div class="bar"><div style="width:'+(100*a/b)+'%"></div></div><small>'+note+'</small></div>'
function selectTrial(t){
 choice=t
 for(const el of all("#matrix button"))el.setAttribute("aria-pressed",el.dataset.id===t.id)
 let [_,color,desc]=names[t.reason], notes={
 pass:"原始验收通过，交付文件与独立验收记录已关联。",physical_failure:"终稿做过同版本预览。旧版预览未检查铜层，原生物理检查未通过。",
 engine_error:"旧版仿真器出现异常。独立复核对相同提交给出通过，正式记录仍为未决。",
 invalid_schema:"预览工具收到无效参数，没有返回有效设计反馈。",timeout:"达到会话时限，缺少最后一条请求的用量。",output_cap:"达到输出上限，未提交完整设计。"
 }
 let preview={same:"有一份预览与终稿设计指纹相同",different:"预览记录中找不到与终稿相同的设计指纹",absent:"没有有效预览"}[t.preview]
 let timeline=t.events.map((e,i)=>{
  let a=e.action==="submit_design"?"提交":e.action==="preview_design"?(e.recorded?"预览":"预览参数错误"):e.stop==="max_tokens"?"达到上限":"请求超时"
  let spend=e.tokens?fmt(e.tokens[0])+" 入 / "+fmt(e.tokens[1])+" 出":"用量缺失"
  return "<li>"+a+(e.matches_final&&e.action==="preview_design"?" · 与终稿相同":"")+"　<small>"+spend+"</small></li>"
 }).join("")
 let evidence=t.delivered?'<details><summary>复核凭证</summary><small>全部交付文件摘要</small><br><code>'+t.submission+'</code><br><small>原生结果摘要</small><br><code>'+t.evidence+'</code><p class="muted">独立复核　'+(t.shadow==="pass"?"通过":"未通过")+' · '+t.review_reason+'</p></details>':''
 q("#info").innerHTML='<div class="kicker">'+t.id+' / '+t.product+' / 第 '+t.repeat+' 轮</div><div class="row"><h2>'+short(t.model)+'</h2><span class="badge '+color+'">'+desc+'</span></div><dl><div><dt>用时</dt><dd>'+t.seconds.toFixed(1)+' s</dd></div><div><dt>输出 Token</dt><dd>'+fmt(t.output_tokens)+'</dd></div><div><dt>有效预览</dt><dd>'+t.previews+' 次</dd></div></dl><p class="hint">'+notes[t.reason]+'</p><ol>'+timeline+'</ol>'+(preview?'<p class="muted">'+preview+'。</p>':'')+evidence
}
function refresh(){
 let s=exp.strata[batch],t=s.totals
 for(let b of all("#strata button"))b.setAttribute("aria-pressed",b.dataset.k===batch)
 q("#context").innerText="每场 "+fmt(s.cap)+" 输出 Token · "+s.seconds+" 秒"
 q("#metrics").innerHTML=card("正式通过",t.passed,t.attempts,"单次成功频率 "+(t.pass_at_1*100).toFixed(1)+"%")+card("至少一次通过",t.any_groups,t.groups,"按组合统计 pass@3")+card("三次都通过",t.all_groups,t.groups,"按组合统计 pass³")+card("交付完整文件",t.delivered,t.attempts,t.unresolved+" 次原生验收未决")
 let table="<span></span><b>H01</b><b>H02</b>",trials=[]
 for(let spec of exp.models){
  table+="<h3>"+short(spec.model)+"</h3>"
  for(let product of ["H01","H02"]){
   let row=s.cells.find(c=>c.model===spec.model&&c.product===product)
   trials.push(...row.trials)
   table+='<div class="cell">'+row.trials.map(z=>'<button class="'+names[z.reason][1]+'" data-id="'+z.id+'" aria-label="'+spec.model+' '+product+' 第 '+z.repeat+' 轮 '+names[z.reason][2]+'">'+names[z.reason][0]+'</button>').join("")+'</div>'
  }
 }
 q("#matrix").innerHTML=table
 for(let b of all("#matrix button"))b.onclick=()=>selectTrial(trials.find(t=>t.id===b.dataset.id))
 q("#legend").innerHTML=Object.entries(names).filter(([n])=>t.reasons[n]).map(([n,v])=>'<span><i class="'+v[1]+'"></i>'+v[2]+' '+t.reasons[n]+'</span>').join("")
 q("#shadow").innerText="若采用独立复核，本批次通过数为 "+t.shadow_passed+"/24，三次都通过的组合为 "+t.shadow_all_groups+"/8。此处只衡量评分敏感性。"
 selectTrial(trials.find(x=>choice&&x.model===choice.model&&x.product===choice.product&&x.repeat===choice.repeat)||trials.find(x=>x.reason==="engine_error")||trials[0])
 q("#accounting").innerHTML=cells(["批次","请求数","缺用量","已报 Token","每次通过¹"],batches.map(k=>{
   let v=exp.strata[k].totals
   return [label[k],v.requests,v.missing_requests,fmt(v.reported_tokens),fmt(v.reported_tokens_per_pass)]
 }))+'<p class="foot">¹ 全组已报输入与输出之和除以正式通过数。缺失任一请求时不计算。独立的 '+exp.controls.totals.attempts+' 场确定性基线有 '+exp.controls.totals.passed+' 场通过，未并入模型结果。两道产品题不足以给模型排名。</p>'
}
function compare(){
 let p=exp.pairs[+q("#pair").value],blocks={全部:p.overall,...p.products}
 q("#comparison").innerHTML='<div class="pairgrid">'+Object.entries(blocks).map(([k,r])=>'<div><h3>'+k+'　'+r.pairs+' 对</h3><p>新增通过 <b>'+r.gained+'</b>　通过转失败 <b>'+r.lost+'</b><br>两次都通过 '+r.both+'　两次都未过 '+r.neither+'</p></div>').join("")+'</div><p>新增通过中有 '+p.overall.gained_above_old_limit+' 次实际输出超过旧上限。重复编号用于对齐观察，无法据此把变化归因于输出预算。</p>'
}
q("#pair").innerHTML=exp.pairs.map((p,i)=>'<option value="'+i+'">'+p.left/1000+'k → '+p.right/1000+'k</option>').join("")
q("#pair").value="1"
q("#pair").onchange=compare
q("#strata").innerHTML=batches.map(k=>'<button data-k="'+k+'">'+label[k]+'</button>').join("")
for(const el of all("#strata button"))el.onclick=()=>{batch=el.dataset.k;refresh()}
for(const el of all("nav button"))el.onclick=()=>{
 for(let b of all("nav button")){
   b.setAttribute("aria-pressed",el===b)
   q("#"+b.dataset.panel).hidden=el!==b
 }
}
let f=dev.v51,r=dev.v52,d=dev.v58
q("#dev").innerHTML='<div class="hero"><h1>对照实验测到了什么？</h1><p>下列设计来自确定性程序。每张表分别统计工单、草稿或判读样本，没有新增模型会话。</p></div><div class="grid"><section><h2>局部查询 · 3 块开发板</h2>'+cells(["工况","通过","物理失败","拒答","争议"],Object.entries({full:"完整",masked:"遮蔽",obstacle:"新障碍"}).map(([k,v])=>{let a=f.by_arm[k];return [v,(a.pass||0)+"/"+f.orders,a.physical_failure||0,a.declined||0,a.disputed||0]}))+'<p>v47 的四道工单均有合格交付。v51 遮蔽局部几何后无确认通过，保留一项原生诊断漂移。</p></section><section><h2>同稿复核 · 12 份初稿</h2>'+cells(["策略","通过","修复","改动合格稿","争议"],Object.entries({report:"只报告",restart:"重做",revise:"修订"}).map(([k,v])=>{let a=r.arms[k];return [v,a.passes+"/"+a.attempts,a.repaired+"/"+a.damaged,a.clean_changed+"/"+a.clean,a.statuses.disputed]}))+'<p>v52 三组共用同一份争议稿。修订组另有一次拒答。重做组改动了全部四份合格初稿。</p></section></div><section><h2>第二判读器 · 先看误拒</h2>'+cells(["版本","确认数","等价样本","缺陷样本"],["v53","v56","v57"].map(k=>[k,dev[k].confirmed+"/"+dev[k].cases,dev[k].equivalents,dev[k].defects]))+'<p>v53 的独立判读器误拒 12 份等价设计。v54 单独解释了 '+dev.v54.matched+' 份接点相关记录，未改旧成绩。v55 启动前中止。v56 仍有误拒。v57 沿用 v56 的原生结果重判，新增原生观测为零。</p></section><section><h2>共用读口 · 1 块自建板</h2>'+cells(["策略","交付成功","冲突时拒答"],Object.entries({carry:"沿用",fixed:"零附加负载",middle:"中位负载",joint:"联合规划"}).map(([k,v])=>[v,d.delivered[k]+"/"+d.feasible_per_strategy,d.conflict_abstentions[k]?"是":"否"]))+'<p>v58 四个可行工单加一道不可行对照。每批 '+d.native_per_batch[0]+' 项原生验收包含校准样本。两次重复只检查可复现性。</p></section>'
let e=evidence.public_calibration
q("#ext").innerHTML='<div class="hero"><h1>PCBA-Bench 官方任务校准</h1><p>10 道公开题中有 '+e.paired+' 道在当前环境同时复现了参考解满分和空提交零分。这是运行环境检查，未运行参评模型。</p></div><section><h2>首次终评 · '+e.attempts+' 次</h2>'+cells(["公开题","空提交","参考解","成对校准"],Object.entries(e.tasks).map(([n,t])=>[n,t.noop??"未评分",t.reference??"未评分",t.calibrated?"<b>通过</b>":"未完成"]))+'<p>原生环境为 KiCad 9.0.8 与 ngspice 44.2。保留 '+e.partial+' 次部分分和 '+e.missing+' 次未评分。超时、宿主兼容性和权限限制均可能影响复现，不能按模型答错处理。</p><p class="foot">固定发布版本　<code>'+e.context.revision+'</code></p></section>'
compare();refresh()
"""


def render(data):
    # The caller verifies the complete archived payload against a code-pinned digest.
    raw = json.dumps(
        data, ensure_ascii=False, sort_keys=True, allow_nan=False, separators=(",", ":")
    )
    safe = raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return HTML.replace("__CSS__", CSS).replace("__JS__", JS).replace("__DATA__", safe)
