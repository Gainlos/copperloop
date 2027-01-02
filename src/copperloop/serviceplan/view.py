"""Self-contained presentation of the recorded service decisions and signed reserves."""

import json

from ..servicebench import policy
from . import study


def render(summary, graded, record):
    rows = []
    for results, batch in zip(graded, record["batches"], strict=True):
        local = {}
        for name, s in batch["sessions"].items():
            points = []
            g = results[name]
            for t in s["ledger"]:
                if t["name"] in ("measure", "preview"):
                    points.append(
                        dict(
                            parts=t["args"].get("parts", {}),
                            action=t["name"],
                            m=t["reply"]["margins"],
                        )
                    )
            if "margins" in g:
                points.append(dict(**s["decision"], action="deliver", m=g["margins"]))
            local[name] = dict(g=g, decision=s["decision"], steps=points)
        rows.append(local)
    data = dict(
        rows=rows,
        orders={k: policy.conditions(v) for k, v in policy.SELECTED.items()},
        arms=list(study.ARMS),
        summary=summary,
    )
    return HTML.replace(
        "__DATA__",
        json.dumps(data, separators=(",", ":"), ensure_ascii=True, allow_nan=False).replace(
            "<", "\\u003c"
        ),
    )


HTML = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>换件之前，先测一次 · CopperLoop</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f5f6f3;color:#142d32;font:15px/1.55 system-ui,sans-serif}main{max-width:1160px;margin:auto;padding:30px clamp(12px,3vw,42px)}
header, .line{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}header{padding-bottom:18px;border-bottom:1px solid #c9d6d0}
.brand{font:700 14px ui-monospace,monospace;letter-spacing:.04em}.brand b{color:#a4401e}small,.note{color:#526568}small{font-size:12px}
h1{font-size:clamp(26px,4.7vw,51px);line-height:1.18;margin:27px 0 13px;letter-spacing:-.03em}p{margin:0 0 14px}h2{font-size:18px;margin:0 0 12px}h3{font-size:15px;margin:8px 0}
#stats{display:grid;grid-template-columns:repeat(5,1fr);gap:10px;margin:21px 0}button,select{font:inherit;color:inherit;background:white;border:1px solid #d0ddd7;border-radius:6px;cursor:pointer;padding:6px 9px}
button:hover{border-color:#0f7564}button:focus-visible,select:focus-visible{outline:3px solid #ca7823;outline-offset:2px}
#stats button{text-align:left;padding:13px 15px}#stats strong{display:block;font:650 30px/1.45 system-ui;font-variant-numeric:tabular-nums}strong em{font:400 15px system-ui;color:#6f8082}
#stats i{display:block;height:4px;background:#e5ece9;margin:5px 0 9px}#stats i b{display:block;background:#087562;height:4px}
#stats .chosen{box-shadow:inset 0 0 0 2px #0d6156;border-color:#0d6156}
#work{display:grid;grid-template-columns:1fr 1.3fr;gap:15px}section{padding:20px;background:#fff;border:1px solid #dce4df;border-radius:12px;min-width:0}
#grid{display:grid;grid-template-columns:43px repeat(5,minmax(0,1fr));gap:5px;font-size:13px;align-items:center;text-align:center}
#grid button{padding:6px 0;border:1px solid transparent;line-height:1.3;font-weight:550}#grid .active{outline:2px solid #173b42;outline-offset:0}
.ok{background:#d9f1e9;color:#07624f}.bad{background:#fae6dd;color:#993a18}.thin{background:#f7edc9;color:#715218}#grid .id{font:650 13px ui-monospace,monospace}
#work .note{font-size:13px;margin-top:14px}#result{border-radius:6px;padding:10px 12px;margin:10px 0 8px;overflow-wrap:anywhere}#result b{display:block;font-size:14px}
#steps{display:flex;flex-wrap:wrap;gap:6px}#steps button{font-size:13px}#steps button.current{background:#183a40;color:#fff}
#parts{font:600 14px ui-monospace,monospace;margin:15px 0 8px;overflow-wrap:anywhere}
.metric{display:grid;grid-template-columns:86px 1fr 108px;align-items:center;padding:6px 0;border-top:1px solid #eff1ef;font-size:13px}
.metric span:last-child{text-align:right;font:13px ui-monospace,monospace}.metric i{height:7px;background:#edf1ef;position:relative;border-radius:4px}
.metric i:before{content:"";width:1px;height:15px;background:#809594;position:absolute;top:-4px;left:50%}.metric b{position:absolute;top:0;height:100%;background:#0b816d;min-width:1px}
.loss{color:#ad4021}.loss i b{background:#bb5024}footer{margin:18px 0 5px;font-size:13px;color:#526568}select{padding:4px 8px;font-size:13px}
@media(max-width:860px){#work{grid-template-columns:1fr}#stats{gap:5px}#stats button{padding:10px 7px}#stats strong{font-size:24px}section{padding:15px}}
@media(max-width:580px){main{padding-top:16px}#stats{grid-template-columns:repeat(6,1fr);margin:14px 0}#stats button{grid-column:span 2;font-size:13px}#stats button:nth-child(n+4){grid-column:span 3}#stats strong{font-size:22px}#stats small{font-size:11px}#grid{grid-template-columns:32px repeat(5,minmax(0,1fr));gap:4px;font-size:12px}#grid button{min-height:32px}section{padding:11px}.metric{grid-template-columns:70px 1fr 99px;font-size:12px}.metric span:last-child{font-size:12px}.note{font-size:13px}#work{gap:10px}}
</style>
<main>
<header><div class="brand">COPPER<b>LOOP</b> / SERVICE LAB</div><small>v1.14.3　·　单板开发对照</small></header>
<h1>换件之前，先测一次</h1>
<p>同一套名义参数计算，加上 11 次预览，修正了 4 张工单。完整容差枚举无需预览即可通过全部 12 张。</p>
<div class="line"><small>选策略或工单查看过程。两批只验证可复现性。</small><select id="batch" aria-label="执行批次"><option value="0">正序执行</option><option value="1">反序执行</option></select></div>
<div id="stats"></div>
<div id="work">
<section><h2>12 张工单的交付结果</h2><div id="grid"></div>
<div class="note">绿格满足全部条件。红格有越界或多改了元件。黄格按需转人工，但证据不够精简。「复核」表示给出了最小冲突集。</div></section>
<section><div class="line"><h2 id="title"></h2><small id="cost"></small></div>
<div id="params" class="note"></div>
<div id="result" aria-live="polite"></div>
<h3>电路模型与交付</h3><div id="steps"></div><div id="parts"></div><div id="meter"></div>
<div class="note" id="explain"></div></section></div>
<footer>同一台公开扩展坞上的五组确定性程序，未调用语言模型。工单中的电压与电流是理想电路模型的估计。独立检查了 9 种实际工程，KiCad 10 留有原板的 8 个孔距错误。仅限开发验证。</footer>
</main>
<script>
const D=__DATA__,get=x=>document.getElementById(x),labels={keep:'保留',fixed:'固定',nominal:'名义',feedback:'反馈',corners:'端点'},long={keep:'保留原样',fixed:'固定换件',nominal:'名义计算',feedback:'测量反馈',corners:'容差端点'},axes={shed:'关断',recover:'恢复',ceiling:'静态上界',short:'持续短路',active:'开通',feed:'供电偏置',bleed:'放电电流',reference:'参考电流'};
let order='B05',arm='feedback',index=1;
const batch=()=>+get('batch').value,row=(o,a)=>D.rows[batch()][o+'-'+a],status=g=>g.ok?'ok':g.review_required?'thin':'bad';
function tag(g){return g.reason==='minimal'?(g.parts?'换'+g.parts:'保留'):({bounded_review:'复核',excess_changes:'多改',unsupported_review:'冗余',failed_limits:'越界'})[g.reason]||'异常'}
function bill(b){return Object.entries(b).map(([k,v])=>k+' → '+v+' Ω').join('　')||'原始配置'}
function pick(o,a){order=o;arm=a;index=row(o,a).steps.length-1;draw()}
function btn(parent,txt,f,c=''){let b=document.createElement('button');b.innerHTML=txt;b.onclick=f;b.className=c;get(parent).append(b);return b}
function draw(){
 const table=batch()?D.summary.reverse:D.summary.arms;
 get('stats').innerHTML='';
 for(const a of D.arms){let g=table[a];btn('stats',long[a]+'<strong>'+g.passed+'<em> / 12</em></strong><i><b style="width:'+g.passed/12*100+'%"></b></i><small>'+g.calls+' 次调用</small>',()=>pick(order,a),a===arm?'chosen':'')}
 get('grid').innerHTML='<span></span>'+D.arms.map(a=>'<b>'+labels[a]+'</b>').join('');
 for(const o of Object.keys(D.orders)){let id=document.createElement('span');id.className='id';id.textContent=o;get('grid').append(id);
 for(const a of D.arms){let g=row(o,a).g;let b=btn('grid',tag(g),()=>pick(o,a),status(g)+(arm===a&&o===order?' active':''));b.setAttribute('aria-label',o+' '+long[a]+' '+tag(g));b.setAttribute('aria-pressed',arm===a&&o===order)}}
 let x=row(order,arm),g=x.g,p=D.orders[order];
 get('title').textContent=order+' · '+long[arm];get('cost').textContent=g.calls+' 次调用 · '+g.previews+' 次预览 · '+(g.elapsed_ms/1000).toFixed(2)+' s';
 get('params').textContent='附加 '+p.extra_nf+' nF　泄漏 '+p.leak_ua+' µA　恢复 '+p.recovery_us+' µs　保护带 '+p.guard_mv+' mV　供电上限 '+p.feed_ua+' µA';
 let note=x.decision.review?'转人工 · '+x.decision.review.map(k=>axes[k]).join(' + '):bill(x.decision.parts);
 if(g.review_required&&!g.ok)note+='。仅关断和恢复已足以排除全部方案。';
 get('result').className=status(g);get('result').innerHTML='<b>最终判定 · '+({minimal:'通过 · 改件数最少',bounded_review:'通过 · 最小冲突集',unsupported_review:'未通过 · 证据有冗余',excess_changes:'未通过 · 可以保留原样',failed_limits:'未通过 · '+(g.failures||[]).map(k=>axes[k]).join('、')+'超限'})[g.reason]+'</b>'+note;
 step(index);
}
function step(i){index=i;const x=row(order,arm),s=x.steps[i];get('steps').innerHTML='';
 x.steps.forEach((r,j)=>btn('steps',r.action==='preview'?'预览 '+j:r.action==='measure'?'原始':'交付复验',()=>step(j),i===j?'current':''));
 get('parts').textContent=bill(s.parts);get('meter').innerHTML='';
 for(const [k,text] of Object.entries(axes)){let v=s.m[k],unit=['feed','bleed','reference'].includes(k)?'µA':'mV',w=47*Math.log1p(Math.abs(v))/Math.log(10001);
 get('meter').insertAdjacentHTML('beforeend','<div class="metric '+(v<0?'loss':'')+'"><span>'+text+'</span><i><b style="'+(v<0?'right':'left')+':50%;width:'+w+'%"></b></i><span>'+(v>=0?'+':'')+v.toFixed(3)+' '+unit+'</span></div>')}
 get('explain').textContent='中线为零余量，向左为越界。条长按 log(1 + 绝对值) 显示。每项独立判断，mV 与 µA 不相加。'
}
get('batch').onchange=draw;draw()
</script></html>"""
