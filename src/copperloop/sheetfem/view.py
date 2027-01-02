"""Explore signed resistance errors across every analytical strip."""

import json


def render(data):
    rows = data["trial"]["calibration"]
    narrow = [
        [r["um"], r["angle"], r["step"], r["phase"], r["grid"]["mohm"], r["fem"]["mohm"]]
        for r in rows
    ]
    return HTML.replace("__ROWS__", json.dumps(narrow, allow_nan=False, separators=(",", ":")))


HTML = """<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>旋转铜条 · CopperLoop 1.12.1</title>
<style>
*{box-sizing:border-box}body{max-width:1280px;margin:auto;padding:30px 5vw;color:#203432;background:#f7f6f1;font:15px/1.6 system-ui,sans-serif;font-variant-numeric:tabular-nums}
header{display:flex;justify-content:space-between;font:700 13px monospace;letter-spacing:1px;padding-bottom:14px;border-bottom:1px solid #8fa29c}
h1{font-size:clamp(24px,3vw,34px);line-height:1.4;margin:24px 0 6px}
p{color:#526963;margin:5px 0 18px}
main{display:grid;grid-template-columns:1.32fr 1fr;gap:18px}
section{padding:22px;background:white;border:1px solid #d6d9d2;border-radius:12px;min-width:0}
h2{font-size:18px;margin:0 0 10px}.controls{display:flex;gap:10px;flex-wrap:wrap;margin-bottom:12px}
label{flex:auto;color:#526963;font-size:14px}
button,select{font:inherit;cursor:pointer;border-radius:6px;}
select{color:#203432;display:block;width:100%;margin-top:4px;background:white;padding:7px 10px;border:1px solid #aec3b9}
.grid{display:grid;grid-template-columns:46px repeat(4,minmax(0,1fr));gap:6px;align-items:center;margin:12px 0 14px}
.grid span{text-align:center;font:600 13px system-ui}.grid button{padding:10px 0;color:#174841;background:#e5f2eb;border:none;font-size:14px;font-weight:600}
.grid .low{background:#cde3f2;color:#1a4362}.grid .high{background:#ffe2cc;color:#8e380b}
.grid .extreme{background:#913819;color:white}.grid [aria-pressed=true]{outline:2px solid #1b3f36;outline-offset:2px}
small{display:block;color:#566963;font-size:13px}svg{display:block;width:100%;border-radius:10px;background:#123532}
dl{margin:9px 0 0}dl div{display:flex;justify-content:space-between;gap:10px;padding:9px 0;border-bottom:1px solid #d9e4dd}
dd{font-weight:650;margin:0}h3{font-size:15px;margin:15px 0 5px}
footer{margin-top:16px}.stats{display:flex;gap:10px;flex-wrap:wrap;margin:14px 0}
.stats div{background:#edf1ea;border-radius:10px;padding:12px 16px;flex:auto}
strong{margin-top:4px;display:block;font:700 21px ui-monospace,monospace}
@media(max-width:820px){main{grid-template-columns:1fr}body{padding:18px 4vw}section{padding:16px}}
@media(max-width:480px){.grid{grid-template-columns:30px repeat(4,minmax(0,1fr));gap:5px}
.grid button,.grid span{font-size:11px}.grid button{font-size:clamp(10px,3vw,12px);padding:11px 0;letter-spacing:-.25px}header{font-size:11px}.stats{gap:6px}
.stats div{padding:7px 10px}strong{font-size:18px}body{font-size:14px}.grid{margin:13px 0}}
</style>
<header><span>COPPERLOOP / CALIBRATION</span>1.12.1</header>
<h1>铜条旋转后，算出的电阻会变吗？</h1>
<p>两端电极间距 8 mm，铜厚 35 µm。改变走线角度，比较两种算法和解析值。下方统计覆盖全部 336 组。</p>
<div class="stats"><div>方格法误差超过 5%<strong>207 / 336</strong></div>
<div>贴边三角网格误差不超过 0.1%<strong>336 / 336</strong></div><div>三角网格最大误差<strong>0.0031%</strong></div></div>
<main><section>
<div class="controls">
<label>算法<select id="method"><option value="4">方格</option><option value="5">三角网格</option></select></label>
<label>宽度（µm）<select id="width"><option>200</option><option>250</option><option>400</option><option>1000</option></select></label>
<label>网格起点<select id="shift"><option>0.25</option><option selected>0.5</option><option>0.75</option></select></label></div>
<small>行是旋转角，列是目标间距（µm）。点击误差查看该组阻值。</small>
<div class="grid" id="grid"></div><small>蓝色表示低估超过 5%，橙色表示高估超过 5%，深色表示高估超过 25%。方格法保留一位小数，三角网格法保留四位小数，细节栏显示更多位数。</small>
</section>
<section><h2 id="title"></h2>
<svg role="img" aria-label="放大的铜条中段与方格采样点" viewBox="0 0 430 190">
<rect id="strip" x="-400" width="1300" fill="#ce915b"/>
<g id="points"></g>
</svg>
<small>铜条中段放大示意。浅色点表示方格法计入的网格中心，三角网格法直接沿铜边建立单元。</small>
<dl aria-live="polite" id="detail"></dl>
<h3>如何使用这些结果</h3>
<small>先看表格中的大误差位置，再切换起点和算法。直铜条可检验几何离散误差，无法代表真实焊点、温度变化或转换器精度。</small>
</section></main><footer><small>保留首版三角网格 151 组边界检查失败的记录。修改为按有向边界识别内外后重跑全部组合。方格法还包含端部等势取样位置的影响。所有结果均为本地校准。</small></footer>
<script>
const rows=__ROWS__,get=id=>document.getElementById(id);
let angle=45,step=75;
const pct=(v,ref)=>(v/ref-1)*100;
function detail(r){
 angle=r[1];step=r[2];const w=r[0],s=r[3],ref=4000/w;
 get("title").textContent=angle+"° · "+w+" µm 宽 · "+step+" µm 间距";
 get("detail").innerHTML=[["解析值",ref.toFixed(4)+" mΩ"],["方格",r[4].toFixed(4)+" mΩ"],["三角网格",r[5].toFixed(4)+" mΩ"],["方格相对误差",pct(r[4],ref).toFixed(4)+"%"],["三角网格相对误差",pct(r[5],ref).toFixed(5)+"%"]].map(([k,v])=>"<div><dt>"+k+"</dt><dd>"+v+"</dd></div>").join("");
 const u=Math.min(.25,100/w),h=w*u,a=angle*Math.PI/180;
 const strip=get("strip");strip.setAttribute("y",95-h/2);strip.setAttribute("height",h);strip.setAttribute("transform","rotate("+angle+" 215 95)");
 let dots="";
 for(let j=Math.floor(-95/(u*step));j<95/(u*step);j++)for(let i=Math.floor(-215/(u*step));i<215/(u*step);i++){
 const x=(i+s)*step,y=(j+s)*step,inside=Math.abs(y*Math.cos(a)-x*Math.sin(a))<=w/2+1e-9;
 const cx=215+x*u,cy=95+y*u;
 if(cx>=0&&cy>=0&&cx<=430&&cy<=190)dots+='<circle cx="'+cx+'" cy="'+cy+'" r="'+Math.min(2,u*step*.29)+'" fill="'+(inside?"#fff2c5":"#6b8a82")+'"/>'
 }
 get("points").innerHTML=dots;
 [...get("grid").querySelectorAll("button")].forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.k===angle+"-"+step)));
}
function show(){
 const code=+get("method").value,w=+get("width").value,s=+get("shift").value,m=get("grid");
 m.innerHTML="<span>°</span>"+[100,75,50,25].map(x=>"<span>"+x+"</span>").join("");
 let chosen;
 rows.filter(r=>r[0]===w&&r[3]===s).forEach(r=>{
 if(r[2]===100){const item=document.createElement("span");item.textContent=r[1]+"°";m.append(item)}
 const b=document.createElement("button"),v=pct(r[code],4000/w);b.textContent=(Math.abs(v)<(code===5 ? .00005 : .05)?0:v).toFixed(code===5?4:1)+"%";
 b.dataset.k=r[1]+"-"+r[2];b.className=v< -5?"low":v>25?"extreme":v>5?"high":"";
 b.setAttribute("aria-label",r[1]+" 度 "+r[2]+" 微米 "+v.toFixed(5)+"%");b.onclick=()=>detail(r);m.append(b);
 if(r[1]===angle&&r[2]===step)chosen=r
 });detail(chosen)
}
document.querySelectorAll("select").forEach(el=>el.onchange=show);show();
</script></html>"""
