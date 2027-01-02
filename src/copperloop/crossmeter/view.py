"""A self-contained outcome map and decision trail for all 512 starting variants."""

import json

from ..blindprobe import instrument
from . import study


def render(summary, scores, grid):
    data = dict(
        arms=instrument.ARMS,
        keys=study.KEYS,
        summary=summary,
        parts=[study.design(x) for x in study.LEVELS],
        m=[study.measurement(x) for x in study.LEVELS],
        rows=[
            {
                a: [s["status"], s["first"], s["decision"], grid[k][a]["points"]]
                for a, s in scores[k].items()
            }
            for k in study.KEYS
        ],
        difficulty=[scores[k]["hold"]["minimum"] for k in study.KEYS],
    )
    return HTML.replace(
        "__MODEL__",
        json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c"),
    )


HTML = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1"><title>512 种起点 · CopperLoop</title>
<style>
:root{--fg:#142939;--muted:#536672;--line:#d8e1e4;--ink:#133e64;--green:#006f64;--cream:#f5f7f8}
*{box-sizing:border-box}body{margin:0;color:var(--fg);background:var(--cream);font:15px/1.6 system-ui,sans-serif}main{max-width:1220px;margin:auto;padding:24px clamp(12px,3vw,44px)}
h1,h2,h3,p{margin:0}h1{font-size:clamp(25px,4.2vw,44px);letter-spacing:-.035em;line-height:1.25;margin:24px 0 9px}h2{font-size:19px}h3{font-size:15px}
p{max-width:880px}header,.line{display:flex;align-items:center;justify-content:space-between;flex-wrap:wrap;gap:8px}
header{border-bottom:1px solid var(--line);padding-bottom:16px}.logo{font:750 15px ui-monospace,monospace;color:var(--ink);letter-spacing:.025em}.logo i{color:var(--green);font-style:normal}
button,select,input{font:inherit;color:inherit;border:1px solid #c1d1da;background:white;border-radius:6px;padding:6px 10px;cursor:pointer}button:hover{border-color:var(--ink)}
button:focus-visible,select:focus-visible,input:focus-visible{outline:3px solid #e79438}small,.caption{font-size:13px;color:var(--muted)}
#cards{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:12px;margin:24px 0 15px}
#cards button{text-align:left;border-radius:10px;padding:14px 16px;font-weight:620;display:block;min-width:0}
#cards button.on{background:var(--ink);color:white;border-color:var(--ink)}#cards button.on small{color:#c7deef}#cards small{font-weight:450}
.n{font:700 30px/1.45 system-ui;display:block;font-variant-numeric:tabular-nums}.n span{font-size:14px;font-weight:400;opacity:.82}
section{padding:20px;border-radius:11px;min-width:0;background:white;border:1px solid var(--line);margin-bottom:15px}
#main{display:grid;grid-template-columns:1.07fr 1fr;gap:15px}#maps{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px;margin:12px 0}
.map{display:grid;grid-template-columns:repeat(8,1fr);gap:2px}.pane small{display:block;font:12px/2.1 ui-monospace,monospace}
.map button{aspect-ratio:1;min-width:0;padding:0;border:none;border-radius:2px}.minimal{background:#087f73}.extra{background:#ce8125}.deferred{background:#dce4ea}
.map button:hover,.map button.on{outline:2px solid #0c2034;outline-offset:1px;z-index:2}.map button.off{opacity:.22}
.key{display:inline-block;width:10px;height:10px;margin-right:4px;border-radius:2px}
.tools{display:flex;flex-wrap:wrap;gap:6px;margin:12px 0}.tools button,.tools select{font-size:13px}.tools button.on{background:var(--ink);color:#fff}
#bars{margin:12px 0 14px}.bar{display:grid;grid-template-columns:64px 1fr 82px;align-items:center;gap:8px;margin:8px 0;font-size:13px}
.bar b{background:#e4eaef;display:block;height:10px;border-radius:4px;overflow:hidden}.bar i{background:var(--green);height:100%;display:block}
.bar span:last-child{text-align:right;font:13px ui-monospace,monospace}
#info{margin-top:10px;padding:12px 14px;border-radius:7px;background:#edf4f8;color:var(--ink);font-size:14px}
#info strong{display:block}.status-minimal{color:#006b5d}.status-extra{color:#95500c}.status-deferred{color:#4c5c67}
#slider{display:flex;gap:9px;align-items:center;margin-top:10px}input{padding:0;min-width:0;flex:1;border:0;accent-color:var(--ink)}
#slider button{font-weight:bold;padding:2px 12px}button:disabled{cursor:default;color:#8496a1;border-color:#eef1f4}
#settings{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));padding:10px 0;gap:6px}
#settings div{padding:6px 9px;border-radius:6px;background:#f1f5f8;font-size:13px}#settings b{display:block;font-size:15px;font-variant-numeric:tabular-nums}
#settings div.swap{background:#e2f3ee;color:#055a50}
#meter{font-size:13px;display:grid;grid-template-columns:1fr 1fr;column-gap:14px}
.m{display:flex;justify-content:space-between;flex-wrap:wrap;gap:3px;border-top:1px solid #e5ecef;padding:6px 0}
.m span:last-child{font:12px/1.6 ui-monospace,monospace;color:#096b60}.m.bad span:last-child{color:#ad4225;font-weight:bold}
footer{font-size:13px;color:var(--muted);margin:4px 0 28px}
@media(max-width:950px){#main{grid-template-columns:1fr;gap:0}#cards{gap:7px}#cards button{padding:11px}.pane{max-width:165px}}
@media(max-width:580px){main{padding-top:14px}#cards{grid-template-columns:1fr 1fr;margin-top:16px}#cards button{padding:10px 12px;font-size:14px}.n{font-size:24px}section{padding:13px}#maps{grid-template-columns:repeat(2,minmax(0,1fr));gap:6px 13px}#meter{grid-template-columns:1fr}#settings div{padding:5px;font-size:11px}#settings b{font-size:13px}.line{gap:6px}#cards small{font-size:11px}small,.caption{font-size:12px}.map{gap:3px}header{padding-bottom:12px}}
</style>
<main><header><span class="logo">COPPER<i>LOOP</i>　/　SEARCH</span><small>1.15.3　·　VP-AUX　/　手柄检测子板</small></header>
<h1>16 次尝试，能修好多少种起点？</h1>
<p>同一套电路有 512 种初始配置。线性估计在 347 种起点找到改件最少的解，另有 30 种满足电气条件，却多换了元件。</p>
<div id="cards"></div><div id="main"><section>
<div class="line"><h2>按起点看结果</h2><select id="filter" aria-label="突出最少改件数"><option value="-1">全部难度</option><option value="0">可保留</option><option value="1">最少改 1 处</option><option value="2">最少改 2 处</option><option value="3">最少改 3 处</option></select></div>
<div class="caption">每块对应 R1。R4 从上到下增大，R6 从左到右增大。选取格子查看搜索记录。</div>
<div id="maps"></div><div class="line caption"><span><i class="key minimal"></i>改动最少</span><span><i class="key extra"></i>多改</span><span><i class="key deferred"></i>未找到</span></div>
<h3 style="margin-top:20px">按最少改件数统计</h3><div id="bars"></div>
<div class="caption">每格为一个起点。选择难度只会突出相关格子，分母保持不变。抽样使用单一固定顺序，不能代表所有随机顺序。</div>
</section><section>
<div class="line"><h2 id="title"></h2><select id="job" aria-label="工单"></select></div>
<div id="examples" class="tools"></div><div id="info" aria-live="polite"></div>
<div style="margin-top:16px" class="line"><h3 id="step"></h3><small id="first"></small></div>
<div id="slider"><button id="prev" aria-label="上一步">‹</button><input aria-label="预览步骤" id="tick" type="range" min="0" step="1"><button id="next" aria-label="下一步">›</button></div>
<div id="settings"></div><div id="meter"></div>
<div class="caption">这里显示当前步骤的十项最差余量。负值代表越界。上方的最终选择可能来自更早的预览。绿色阻值表示相对原件有变化。</div>
</section></div>
<footer>每个起点比较四种固定程序。共 2,048 次本地决策，分层抽查 96 个 MCP 隔离会话。两批均与本地记录一致。27 种合格目标都由 KiCad 9 和 10 复验。10 版仍有封装库差异警告。单板静态开发数据，未做独立产品盲测，不能用于车辆安全判断。</footer>
<script>
const D=__MODEL__,get=id=>document.getElementById(id);
const arms={hold:'保留检查',sample:'固定抽样',walk:'邻近搜索',linear:'线性估计'},words={minimal:'通过 · 改件最少',extra:'功能通过 · 改件较多',deferred:'未找到可行方案'},labels=['按下下限','按下上限','松开','开路','短接','10 Ω 桥接','12 V 注入','接点电流','共模上界','电阻功耗'];
let arm='linear',job=8,pos=0;
const row=()=>D.rows[job][arm],fmt=x=>+(x/1000).toFixed(3)+' kΩ',path=()=>[job,...row()[3]];
function button(box,caption,action){let e=document.createElement('button');e.innerHTML=caption;e.onclick=action;box.append(e);return e}
const tiles=[];
for(let i=0;i<512;i++){
 get('job').add(new Option(D.keys[i],i));
 if(i%64===0)get('maps').insertAdjacentHTML('beforeend','<div class="pane"><small>R1 '+fmt(D.parts[i][0])+'</small><div class="map"></div></div>');
 let e=button(get('maps').lastChild.lastChild,'',()=>selectJob(i));
 e.title=D.keys[i]+' · '+D.parts[i].map(fmt).join(' / ');tiles.push(e)
}
for(const [a,i,txt] of [['linear',8,'第 15 次命中'],['walk',64,'第 16 次命中'],['linear',D.rows.findIndex(x=>x.linear[0]==='extra'),'多换元件'],['walk',D.rows.findIndex((x,i)=>D.difficulty[i]===3&&x.walk[0]==='deferred'&&x.linear[0]==='deferred'),'两组均未解']]){
 if(i>=0)button(get('examples'),txt,()=>choose(a,i))
}
function showMap(){
 const f=+get('filter').value;
 tiles.forEach((t,i)=>{let state=D.rows[i][arm][0];t.className=state+(i===job?' on':'')+(f>=0&&D.difficulty[i]!==f?' off':'');t.setAttribute('aria-label',D.keys[i]+' '+words[state]);t.setAttribute('aria-pressed',i===job)})
}
function choose(a,i){
 arm=a;get('cards').innerHTML='';
 for(const k of D.arms){
  let t=D.summary.strata[k].overall;
  let e=button(get('cards'),arms[k]+'<span class="n">'+t.minimal+' <span>/ 512</span></span><small>功能通过 '+t.functional+' · 多改 '+t.excess+'</small>',()=>choose(k,job));
  e.className=arm===k?'on':'';e.setAttribute('aria-pressed',arm===k)
 }
 get('bars').innerHTML=D.summary.strata[a].by_count.map((t,j)=>'<div class="bar"><span>'+(j?'换 '+j+' 颗':'可保留')+'</span><b><i style="width:'+100*t.minimal/t.total+'%"></i></b><span>'+t.minimal+' / '+t.total+'</span></div>').join('');
 selectJob(i)
}
function selectJob(i){
 job=i;get('job').value=String(i);showMap();
 const [status,first,dest,points]=row();
 get('title').textContent=D.keys[i]+' · '+arms[arm];get('tick').max=points.length;
 get('info').innerHTML='<strong class="status-'+status+'">'+words[status]+'</strong>最少改 '+D.difficulty[i]+' 处 · 预览 '+points.length+' / 16 次<br>'+(dest==null?'保留未完成记录':(job===dest?'保留原件':'最终选择')+'　'+D.parts[dest].map(fmt).join(' / '));
 get('first').textContent=first===null?'尚未命中':!first?'原件合格':'首次命中 · 第 '+first+' 次';
 step(dest===null?points.length:path().indexOf(dest))
}
function step(n){
 const p=path();pos=Math.max(0,Math.min(n,p.length-1));const idx=p[pos];get('tick').value=pos;
 get('step').textContent=(pos?'预览 '+pos+' / '+(p.length-1):'初始配置')+(row()[2]===idx?' · 最终选择':'');
 get('prev').disabled=pos===0;get('next').disabled=pos===p.length-1;get('tick').disabled=p.length===1;
 get('settings').innerHTML=D.parts[idx].map((v,j)=>'<div class="'+(v!==D.parts[job][j]?'swap':'')+'">'+['R1 馈电','R4 下限','R6 上限'][j]+'<b>'+fmt(v)+'</b></div>').join('');
 get('meter').innerHTML=D.m[idx].map((v,j)=>'<div class="m '+(v<0?'bad':'')+'"><span>'+labels[j]+'</span><span>'+(v<0?'':'+')+v.toFixed(2)+' '+(j===7?'µA':j===9?'mW':'mV')+'</span></div>').join('')
}
get('prev').onclick=()=>step(pos-1);get('next').onclick=()=>step(pos+1);get('tick').oninput=e=>step(+e.target.value);
get('job').onchange=e=>selectJob(+e.target.value);get('filter').onchange=showMap;
choose(arm,job)
</script></html>"""
