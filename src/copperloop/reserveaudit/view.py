"""An offline, read-only view of the verified development data."""

import json

from . import frontier as f


def render(rows):
    payload = dict(
        options=f.e.inv.OPTIONS,
        domains=f.e.inv.f.DOMAINS,
        designs=[dict(id=i, **d) for i, d in rows.items()],
    )
    return PAGE.replace(
        "DATA_HERE",
        json.dumps(payload, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c"),
    )


PAGE = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<link rel="icon" href="data:,"><title>库存工单 · 余量与改线 | CopperLoop</title>
<style>
*{box-sizing:border-box}body{margin:0;font:16px/1.65 system-ui,sans-serif;color:#163e3c;background:#f5f5ed}
main{max-width:1060px;margin:auto;padding:32px 5vw}nav,header,.controls,.quick,.entry{display:flex;gap:12px;align-items:center;flex-wrap:wrap}
nav{font:700 13px monospace;letter-spacing:1px;justify-content:space-between;padding-bottom:17px;border-bottom:1px solid #acbdb3}
h1{font-size:clamp(27px,4vw,43px);line-height:1.25;letter-spacing:-.04em;margin:27px 0 6px}
h2{font-size:21px;margin:12px 0}p{margin:0 0 16px}small,label,footer,summary{font-size:14px;color:#476661}
section{background:white;border:1px solid #d9e3dd;border-radius:16px;padding:20px;margin:20px 0}
input,button{background:white;color:inherit;border:1px solid #98b5ac;padding:9px 13px;border-radius:8px;font:inherit;max-width:100%}
input{display:block;width:160px;font-weight:650;font-variant-numeric:tabular-nums}
button,summary{cursor:pointer}button:hover,button:focus-visible{border-color:#006a56;background:#d9f4e9}
.controls{align-items:end}.quick{margin-top:15px;gap:8px}.quick button{padding:5px 11px;font-size:14px}
#run{background:#0d6455;color:white}.flag{font-weight:700;color:#086550}
.warn{color:#924900}#stock{font:14px/1.75 monospace;margin-top:14px;white-space:pre-wrap;overflow-wrap:anywhere}
.entry{border:1px solid #d6e1dc;border-radius:12px;padding:14px;margin:9px 0;background:#fff;display:grid;grid-template-columns:1fr 1.1fr 1fr 1fr}
.entry.active{background:#e2f4ec;border-color:#0d725e}
b{display:block;font-size:20px;font-variant-numeric:tabular-nums}
.under{grid-column:1/-1;font-size:14px;border-top:1px solid #cddcd4;padding-top:8px;overflow-wrap:anywhere}
.meter{height:5px;background:#dae3df;border-radius:6px;margin:7px 0}
i{background:#147558;height:100%;display:block;border-radius:6px}
.cost i{background:#b36728}footer{margin-top:20px}details{margin-top:22px}
@media(max-width:660px){main{padding:18px 4vw}section,.entry{padding:12px}.entry{grid-template-columns:1fr 1fr;gap:8px}input{width:120px}b{font-size:17px}.controls{gap:7px}nav{font-size:11px}body{font-size:15px}}
</style>
<main>
<nav><span>COPPERLOOP / 113</span><span>VP-AUX · 离线复核</span></nav>
<h1>提高余量，需要多改多少线？</h1>
<p>输入库存工单和想保留的识别余量，查看经过静态核验的方案。优先达到偏好，再尽量少改线。</p>
<section><form id="form" class="controls">
<label>工单编号<input id="order" type="number" min="0" max="175615" step="1" required value="629"></label>
<label>偏好 · mV<input id="target" type="number" min="0" step="any" required value="50"></label>
<button id="run">查看决策</button></form>
<div class="quick"><button data-preset="629,50">629 · 两种选择</button><button data-preset="25888,100">25888 · 五种选择</button>
<button data-preset="629,75">偏好过高</button><button data-preset="3150,50">无合格设计</button></div>
<div id="stock"></div></section>
<article aria-live="polite" id="result"></article>
<details><summary>怎样读这张工单</summary><p>余量是七项最低识别余量，已扣除 15 mV 保护带。达到偏好后优先少改线，再少改过孔。若无法达到偏好，则回退到改线最少的合格方案。库存无解需人工复核。卡片保留每次提高余量时会选到的方案。</p>
<p>每份库存包含 R1、R4、R6 各三种电阻。接法按 R4.1、R7.2、R6.1 排列。改线量是相对固定原板的中心线增删总长，过孔数为增删合计。条形长度相对于当前卡片组的最大值。数字按六位小数的存档值比较。</p></details>
<footer>基于 175,616 种库存与 268 套通过静态端点检查的候选。仅展示同一个开发夹具的既有结果，不运行模型或重新生成工程。没有实物测试。</footer></main>
<script>
const data=DATA_HERE;
const el=id=>document.getElementById(id);
function decode(i){return [Math.floor(i/3136),Math.floor(i/56)%56,i%56].map((j,a)=>data.options[j].map(k=>data.domains[a][k]))}
function solve(stock){
 const matches=data.designs.filter(d=>d.parts.every((x,i)=>stock[i].includes(x)));
 matches.sort((a,b)=>a.mm-b.mm||a.vias-b.vias||b.mv-a.mv||a.id-b.id);
 const chain=[];for(const d of matches)if(!chain.length||chain[chain.length-1].mv<d.mv)chain.push(d);
 return chain
}
function show(){
 const n=el('order').valueAsNumber,t=el('target').valueAsNumber;
 const stock=decode(n),list=solve(stock),box=el('result');
 el('stock').textContent=stock.map((v,j)=>['R1','R4','R6'][j]+'   '+v.join(' / ')+' Ω').join('\\n');
 if(!list.length){box.innerHTML='<h2 class="warn">工单 '+n+' · 转人工复核</h2>库存内没有通过全部电气门槛的方案。降低偏好无法解决。';return}
 const pick=list.find(d=>d.mv>=t),sel=pick||list[0],last=list[list.length-1];
 box.innerHTML='<h2 class="'+(pick?'flag':'warn')+'">工单 '+n+' · '+(pick?'达到 '+t+' mV 偏好':'达不到 '+t+' mV，回退到最少改线')+'</h2>'+
 '<p>最高可达 '+last.mv+' mV。所选方案相对最少改线方案多改 '+(sel.mm-list[0].mm).toFixed(3)+' mm，过孔改动相差 '+Math.abs(sel.vias-list[0].vias)+' 个。</p>'+
 list.map((d,j)=>'<div class="entry '+(sel===d?'active':'')+'" data-id="'+d.id+'"><div><small>方案 '+(j+1)+'</small><b>'+(sel===d?'已选':'可选')+'</b></div>'+
 '<div><small>识别余量 · mV</small><b>'+d.mv+'</b><div class="meter"><i style="width:'+100*d.mv/(last.mv||1)+'%"></i></div></div>'+
 '<div><small>改线 · mm</small><b>'+d.mm.toFixed(3)+'</b><div class="meter cost"><i style="width:'+100*d.mm/(last.mm||1)+'%"></i></div></div>'+
 '<div><small>过孔变化</small><b>'+d.vias+' 个</b></div><div class="under">接法 '+d.top.join(' / ')+'　电阻 '+d.parts.join(' / ')+' Ω</div></div>').join('')
}
el('form').onsubmit=e=>{e.preventDefault();show()};
document.querySelectorAll('[data-preset]').forEach(b=>b.onclick=()=>{const [n,t]=b.dataset.preset.split(',');el('order').value=n;el('target').value=t;show()});
show()
</script></html>"""
