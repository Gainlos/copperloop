"""Small self-contained readout. Only checked archive data enters the page."""

import json

from . import native


def render(record):
    rows = [dict(case=r["case"], samples=r["observations"]) for r in record["data"]["cases"]]
    paths = [native.OLD_HIGH, native.OLD_LOW, native.HIGH, native.LOW]
    payload = json.dumps([rows, paths], allow_nan=False, separators=(",", ":")).replace(
        "<", "\\u003c"
    )
    return TEMPLATE.replace("__PAYLOAD__", payload)


TEMPLATE = """<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>取样点对读数的影响 · CopperLoop</title>
<style>
*{box-sizing:border-box}body{margin:auto;background:#f7f6f1;color:#203433;font:15px/1.58 system-ui,sans-serif;
padding:30px 5vw;max-width:1320px;font-variant-numeric:tabular-nums}
header{display:flex;justify-content:space-between;font:bold 13px monospace;letter-spacing:1px;border-bottom:1px solid #8e9d9a;padding-bottom:14px}
h1{font-size:clamp(26px,3vw,36px);line-height:1.35;margin:28px 0 6px}p{margin:4px 0 14px;color:#536865}
main{display:grid;grid-template-columns:1.1fr 1fr;gap:18px}
section{min-width:0;padding:22px;background:#fff;border:1px solid #d6d9d2;border-radius:13px}
h2{margin:0 0 10px;font-size:18px}.lead{margin-bottom:21px}
nav,.options{display:flex;flex-wrap:wrap;gap:8px;margin-bottom:14px}
button,select{cursor:pointer;font:inherit;background:#fff;border:1px solid #bdccca;border-radius:6px;color:inherit;padding:8px 12px}
button[aria-pressed=true]{color:white;background:#184743;border-color:#184743}
button:hover{border-color:#142f2e}select{display:block;margin-top:4px;width:100%;padding:6px 10px}
label{flex:1 1 auto;font-size:14px}
svg{display:block;width:100%;background:#123734;border-radius:8px}
.number{padding:13px 16px;background:#eff5ef;border-radius:7px;display:flex;align-items:center;justify-content:space-between;
flex-wrap:wrap;gap:5px 14px;margin-top:16px}
strong{font:700 24px ui-monospace,monospace}small,footer{display:block;color:#5a6b69;font-size:13px;line-height:1.7}
small{margin:13px 0}footer{margin:18px 4px}
#desc{margin:14px 0 4px}.bars{display:grid;gap:16px;margin-top:16px}
.row{display:grid;grid-template-columns:86px 1fr 124px;align-items:center;gap:10px;font-size:14px}
.row span:last-child{text-align:right;font-family:ui-monospace,monospace}
.rail{background:#e6eeeb;border-radius:3px;height:11px;position:relative}
i{position:absolute;top:0;bottom:0;background:#70a99c;border-radius:3px}
i:after{content:"";width:3px;background:#184c45;position:absolute;right:0;top:-3px;height:17px}
.active{font-weight:bold;color:#ac4716}.active i{background:#eb9a61}.active i:after{background:#ac4716}
dl{margin:0}dl div{display:flex;justify-content:space-between;gap:8px;padding:10px 0;border-bottom:1px solid #e4ebe7}dd{margin:0;text-align:right;font-weight:650}
.alert{background:#fce6d6}.lower{margin-top:16px}
@media(max-width:870px){main{grid-template-columns:1fr}body{padding:20px 4vw}section{padding:16px}}
@media(max-width:510px){header{font-size:11px}button{font-size:13px;padding:7px 9px}.row{font-size:12px;grid-template-columns:70px 1fr 108px;gap:5px}
body{font-size:14px}strong{font-size:21px}label{flex:1 1 43%}}
</style>
<header><span>COPPERLOOP / SHEET DC</span>1.12.0</header>
<h1>同一张网表，取样点会改变读数吗？</h1>
<p class="lead">切换笔座的取样线，观察主电流流经的铜箔如何影响分流器读数。计算来自重铺后的四层电路板。</p>
<nav id="tabs" aria-label="接线方案"></nav>
<main>
<section><h2>取样位置</h2>
<svg viewBox="0 0 520 263" role="img" aria-label="分流器附近的顶层走线示意">
<defs><pattern id="dots" width="17" height="17" patternUnits="userSpaceOnUse"><circle r="1" fill="#30524f"/></pattern></defs>
<rect width="100%" height="100%" fill="url(#dots)"/>
<g id="map"></g>
<g font-size="14" fill="white"><text x="33" y="38">地回路</text><text x="188" y="38">R1 · 200 mΩ</text>
<text x="424" y="38">负载端</text><text x="30" y="237">采样芯片</text>
<text x="224" y="237" fill="#72ded1">负取样</text><text x="308" y="237" fill="#ffaf71">正取样</text>
<text x="399" y="237" fill="#eee6bd">主电流</text></g></svg>
<p id="desc" aria-live="polite"></p>
<small>局部顶层示意。通孔用圆环表示，图形简化且不显示内层地与电源面。</small>
<div class="options">
<label>分流器接触<select id="contact"><option value="local">局部接触</option><option value="full">整焊盘等势</option></select></label>
<label>负载（mA）<select id="load"><option>250</option><option>25</option></select></label>
<label>网格（µm）<select id="pitch"><option>50</option><option>75</option><option>100</option></select></label>
<label>网格起点<select id="phase"><option>0.25</option><option>0.75</option></select></label></div>
</section>
<section><h2>铜箔引入的电流读数偏差</h2>
<div class="number"><span id="sample"></span><strong id="result"></strong></div>
<div class="bars" id="comparison"></div>
<small id="legend"></small>
<dl id="facts"></dl>
<p class="lower" id="note"></p>
</section>
</main><footer>单一开发板的五种接法。室温稳态模型，标称分流阻值，连续电压读数。假设铜电阻率 0.0175 Ω·mm²/m、孔壁厚度 20 µm。没有计入 ADC 量化、器件偏差、温升或动态响应。这里的估计不能代替实物测量或解释外部评分。</footer>
<script>
const [data,paths]=__PAYLOAD__;
const get=id=>document.getElementById(id);
const names=["原接法","正端远取样","负端接芯片地","单回流孔","主线开路"];
const notes=["两根取样线分别引到分流器焊盘，仍可能与主电流共享焊盘上的一段铜。","正取样从负载端引出，额外测到负载端和分流器之间的压降。","负取样改接芯片地，读数包含一部分地回路压降。","拆除靠近分流器的回流孔。回路电阻增加，独立取样线仍然存在。","笔座负极到分流器的主线被移除，KiCad 发现一处未接。求解器拒绝输出电阻和读数。"];
let selected=0;
const x=v=>40+(v-115)*42,y=v=>72+(v-83.27)*32;
function draw(){
 let s="";
 function wire(path,c,w){s+='<polyline stroke-linejoin="round" stroke-linecap="round" fill="none" stroke="'+c+'" stroke-width="'+w+'" points="'+path.map(([a,b])=>x(a)+','+y(b)).join(' ')+'"/>'}
 function hole(a,b){s+='<circle cx="'+x(a)+'" cy="'+y(b)+'" r="8" stroke-width="5" stroke="#ecd58e" fill="#123734"/>'}
 const c="#cfb576";wire([[115,83.27],[118.3375,83.27]],c,24);
 if(selected!==4)wire([[120.1625,83.27],[125,83.27]],c,26);
 wire([[116.15,87.25],[117.55,87.25],[117.55,87.7]],c,7);
 s+='<rect x="177" y="55" width="83" height="34" rx="3" fill="#697e78"/>';
 for(let a of [118.3375,120.1625])wire([[a,83.02],[a,83.52]],"#ecd58e",23);
 hole(115,83.27);if(selected!==3)hole(116.95,83.27);hole(125,83.27);hole(117.55,87.7);
 wire(paths[selected===1?2:0],"#ffaf71",6);wire(paths[selected===2?3:1],"#72ded1",6);
 for(let j=0;j<3;j++)wire([[115.72,86.25+j*.5],[116.58,86.25+j*.5]],["#72ded1","#ffaf71",c][j],9);
 get("map").innerHTML=s;
}
function paint(){
 draw();get("desc").textContent=notes[selected];
 const load=+get("load").value,contact=get("contact").value,off=+get("phase").value,um=+get("pitch").value;
 const idx=load===250?1:0,fmt=x=>x.toFixed(3),fix=x=>x.toFixed(2);
 [...get("tabs").children].forEach((b,i)=>b.setAttribute("aria-pressed",String(i===selected)));
 function find(r){return r.samples.find(t=>t.um===um&&t.phase===off&&t.contact===contact).values}
 const v=find(data[selected]),m=v?.readings[idx];
 get("sample").textContent=names[selected]+" · "+load+" mA";
 get("result").textContent=m?"+"+fmt(m.bias_ma)+" mA":"不可测";
 get("sample").parentElement.classList.toggle("alert",!m);
 get("comparison").innerHTML=data.slice(0,4).map((row,i)=>{
  const vals=row.samples.filter(t=>t.contact===contact).map(t=>t.values.readings[idx].bias_ma);
  const left=Math.min(...vals),right=Math.max(...vals),width=right*100/(load/100);
  return '<div class="row '+(i===selected?'active':'')+'"><span>'+names[i]+'</span><div class="rail"><i style="width:'+width+'%"></i></div><span>'+fmt(left)+' – '+fmt(right)+'</span></div>'
 }).join("");
 get("legend").textContent="单位为 mA。每行是三档网格与两种起点的读数范围，条形长度取上限。开路不参与比较。";
 const facts=m?[["额外差分电压",fix(m.added_uv)+" µV"],["分流器到电源负端",fmt(v.return_mohm)+" mΩ"],["铜箔造成的触点压降",fmt(m.copper_loss_uv/1000)+" mV"],["触点电压（含分流器）",fmt(m.terminal_mv)+" mV"]]:[["未接数量","1"],["断路检出","12 / 12"]];
 get("facts").innerHTML=facts.map(([k,z])=>"<div><dt>"+k+"</dt><dd>"+z+"</dd></div>").join("");
 get("note").textContent=m?"偏差只反映铜箔对取样的影响。电压按稳压器相对本地地输出 3.3 V 估算。":"其他接法的参考区间保留在上方。";
}
names.forEach((name,i)=>{const b=document.createElement("button");b.textContent=name;b.onclick=()=>{selected=i;paint()};get("tabs").append(b)});
document.querySelectorAll("select").forEach(el=>el.onchange=paint);paint();
</script></html>"""
