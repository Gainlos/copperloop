"""One local HTML instrument with selectable traces and actual period boundaries."""

import json

from . import judge


def render(data, summary):
    rows = []
    for row in data:
        case = judge.verdict(row)
        for target, source in zip(case["phases"], row["phases"], strict=True):
            target.update(
                t=source["clocks"], a=source["amps"], edge=source["edge"][:2], at=source["times"]
            )
        rows.append(dict(**case, raw=row["source"]))
    content = json.dumps(dict(rows=rows, summary=summary), allow_nan=False, separators=(",", ":"))
    return HTML.replace("__RECORDS__", content.replace("<", "\\u003c"))


HTML = r"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<title>CopperLoop · 灯光与接点</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f5f7;color:#13283e;font:15px/1.55 system-ui,"PingFang SC",sans-serif;--ink:#13283e;--muted:#556b80;--teal:#076a61;--red:#ad4524;--line:#dce3e9}main,header{width:min(1176px,94%);margin:auto}header,nav,.bar,.title,.controls,.metrics,.legend{display:flex;align-items:center;justify-content:space-between;gap:12px}header{padding:20px 0;border-bottom:1px solid #cad4dc}header b{font:700 19px/1 system-ui;letter-spacing:-.6px}header i{display:inline-block;vertical-align:-3px;border-radius:20px;border:4px solid #b35f30;border-right-color:#0d8974;width:20px;height:20px;margin-right:9px}code,.code,.readout,big{font-family:ui-monospace,"SFMono-Regular",Consolas,monospace;font-variant-numeric:tabular-nums}small,.muted,footer{color:var(--muted);font-size:13px}h1{font-size:clamp(24px,3.1vw,39px);margin:0;letter-spacing:-.8px}h2{font-size:19px;margin:0}p{margin:6px 0}.title{padding:22px 0 21px}big{font-size:25px;display:block;letter-spacing:-1px;font-weight:650}.overall{display:flex;gap:28px}.lab{display:grid;grid-template-columns:248px minmax(0,1fr);gap:16px;align-items:start}aside,article{background:white;border:1px solid var(--line);border-radius:14px;min-width:0}article{padding:22px 24px}aside{padding:18px}button{font:inherit;cursor:pointer;background:transparent;border:1px solid transparent;color:inherit;border-radius:7px;font-weight:550;padding:6px 12px;white-space:nowrap}button:hover{border-color:var(--teal)}button:focus-visible,input:focus-visible{outline:3px solid #e19037;outline-offset:2px}.tabs{display:flex;background:#eff3f5;padding:3px;border-radius:9px;gap:2px;font-size:13px}.tabs [aria-pressed=true]{background:white;color:var(--ink);box-shadow:0 1px 5px #2344}.case{display:grid;grid-template-columns:minmax(0,1fr) 45px 45px;align-items:center;gap:5px;padding:8px 0;border-bottom:1px solid #eef1f4;font-size:14px}.case button{border-radius:6px;padding:7px 0;background:#e3f2ee;color:var(--teal);font-family:monospace}.case .fail{color:var(--red);background:#ffede5}.case [aria-pressed=true]{background:var(--ink);color:white;box-shadow:inset 0 -3px #e4985a}.case:last-child{border:0}.case:nth-child(7){border-top:1px dashed #a7b6c4}.caption{margin:12px 0 4px}.verdict{font-size:13px;padding:3px 9px;background:#dff4ec;color:var(--teal);border-radius:6px}.fail{color:var(--red);background:#ffede5}.metrics{gap:12px;margin:18px 0 12px;align-items:stretch}.metric{flex:1;min-width:0;border-left:3px solid #229683;padding:0 8px 0 12px}.metric.warn{border-color:#c45830}.warn big{color:var(--red)}big em{font:500 13px system-ui;letter-spacing:0;color:var(--muted)}.metric small{display:block}.explain{border-radius:8px;background:#f0f5f6;padding:12px 15px;font-size:14px;margin:15px 0 18px}.explain.bad{background:#fff3ec;color:#833a1c}.plot{background:#11273b;border-radius:10px;padding:13px 15px 12px;color:#eaf2f8}.plot small{color:#b7cddb}canvas{display:block;width:100%;height:249px;cursor:crosshair;touch-action:pan-y}.legend{justify-content:start;font-size:12px;gap:20px;flex-wrap:wrap}.legend i{display:inline-block;width:15px;height:3px;vertical-align:middle;margin-right:6px}.readout{color:#9aeee1;font-size:14px}input[type=range]{width:100%;margin:8px 0 3px;accent-color:#0a8878;cursor:pointer}.controls{margin:10px 0}.bar{flex-wrap:wrap}.note{margin-top:10px}.link{border:1px solid #b3c8d2;font-size:13px;width:100%;margin-top:15px}.lead{color:var(--muted);font-size:14px}.tag{letter-spacing:1px;font-size:11px;color:#527086}footer{padding:18px 0 30px}details{border-top:1px solid var(--line);margin-top:14px;padding:12px 0 0;overflow-wrap:anywhere}summary{cursor:pointer;font-weight:600}.proof{font-size:13px;margin-top:8px}.proof code{font-size:12px}
@media(max-width:900px){.lab{grid-template-columns:1fr}.matrix{display:grid;grid-template-columns:1fr 1fr;gap:0 24px}.case{padding:4px 0}.caption{display:none}.asidebottom{display:flex;align-items:center;gap:10px}.link{width:auto;margin-top:6px}.asidebottom small{margin-top:5px}.overall{gap:14px}.title{flex-wrap:wrap}.metrics big{font-size:22px}}
@media(max-width:610px){header{padding:13px 0}header b{font-size:17px}.tag{font-size:10px;letter-spacing:0}.title{padding:14px 0;gap:8px}.overall{width:100%;justify-content:start;gap:16px}.overall div{display:flex;gap:6px;align-items:baseline}.overall big{font-size:17px}.overall small{font-size:12px}.lead{font-size:13px}.lab{gap:10px}.matrix{gap:0 10px}.case{grid-template-columns:1fr 25px 25px;font-size:12px;gap:3px}.case button{padding:6px 0}.case span{line-height:1.25}.case:nth-child(7){border:0}.asidebottom{flex-wrap:wrap;gap:0 9px}article,aside{padding:13px}h2{font-size:16px}.metrics{display:grid;grid-template-columns:1fr 1fr;gap:13px}.metric{padding-left:8px}.metric small{font-size:12px}.metric big{font-size:21px}button{padding:6px 9px}.plot{padding:10px}.readout{font-size:12px}.controls{flex-wrap:wrap;gap:6px}.legend{gap:5px 12px}.explain{font-size:13px}.tabs{font-size:12px}.bar{gap:7px}canvas{height:213px}#jump{padding:5px 8px}.proof{font-size:12px}}
@media(max-width:355px){.matrix{gap:0 7px}.case{grid-template-columns:1fr 23px 23px;gap:1px}.lead{font-size:12px}.tabs button{padding:5px 7px}header .tag{font-size:9px}.overall{gap:9px}.overall small{font-size:11px}}
</style></head>
<body><header><b><i></i>CopperLoop</b><span class="tag code">VP-AUX &nbsp;/&nbsp; v1.16.2 &nbsp;·&nbsp; 离线仿真</span></header>
<main><div class="title"><div><h1>灯亮对了，接点仍可能超限</h1><p class="lead">同一块灯控电路，两种手柄配置。分别检查 10 ms 的接点电流和 20 ms 的灯光恢复。</p></div>
<div class="overall"><div><big id="good"></big><small>正常场景通过</small></div><div><big id="caught"></big><small>负例拦截</small></div></div></div>
<div class="lab"><aside><div class="bar"><h2>工况与灯串</h2><small>6 V / 8 V</small></div>
<p class="caption muted">选择电压查看对应波形</p><div id="matrix" class="matrix"></div>
<div class="asidebottom"><button id="jump" class="link"></button><small>✓ 通过　× 拦截　深色为当前选择</small></div></aside>
<article><div class="bar"><h2 id="name"></h2><div class="tabs" id="phase"><button>施加变化</button><button>恢复制动</button></div></div>
<div class="metrics" id="stats"></div><div class="explain" id="why" aria-live="polite"></div>
<div class="controls"><div class="tabs" id="mode"><button>切换瞬间</button><button>完整周期</button><button>接点电流</button></div><small id="total"></small></div>
<div class="plot"><div class="bar"><small id="ylabel"></small><span class="readout" id="readout"></span></div><canvas id="graph" role="img" aria-label="模拟时序波形"></canvas><div class="legend" id="legend"></div></div>
<input type="range" min="0" value="0" id="scrub" aria-label="移动测量光标">
<div id="hint" class="muted"></div>
<details><summary>查看判定依据和数据来源</summary><div id="proof" class="proof"></div></details>
</article></div><footer>本地 ngspice 44.2 行为模型 · 12 V 与 5 V 理想电源 · 同一公开开发题的条件变化。未验证供电响应、硬件时延、整板温升和实车安全。</footer>
</main>
<script>
"use strict";
const D=__RECORDS__,get=id=>document.getElementById(id), rows=D.rows;
const labels=['开路','短路','10 Ω 搭接','12 V 注入','松开手柄','局部 90°C','短路负例'];
let selected=12,phase=0,mode=0,pos=0;
const row=()=>rows[selected], rec=()=>row().phases[phase], isNeg=()=>selected>=12;
const say=(label,v,unit,note,bad=false)=>'<div class="metric '+(bad?'warn':'')+'"><small>'+label+'</small><big>'+v+' <em>'+unit+'</em></big><small>'+note+'</small></div>';
const fmt=(v,n=3)=>Number(v).toFixed(n),num=v=>v.toLocaleString('en-US');
get('good').textContent=D.summary.passed+' / '+D.summary.cases;
get('caught').textContent=D.summary.negative.filter(x=>x.length).length+' / '+D.summary.negative.length;
for(let k=0;k<labels.length;k++){
 const box=document.createElement("div");box.className="case";box.innerHTML="<span>"+labels[k]+"</span>";
 for(let i of [2*k,2*k+1]){const btn=document.createElement("button"), fail=rows[i].failures.length>0;btn.textContent=rows[i].case[1]+(fail?"×":"✓");btn.className=fail?"fail":"";btn.setAttribute("aria-label",labels[k]+" "+rows[i].case[1]+" V "+(fail?"拦截":"通过"));btn.onclick=()=>{selected=i;phase=0;render()};box.append(btn)}
 get("matrix").append(box)
}
get("jump").onclick=()=>{selected=(isNeg()?2:12)+selected%2;phase=0;render()};
function pressed(name,index){get(name).querySelectorAll("button").forEach((b,i)=>b.setAttribute("aria-pressed",String(index===i)))}
for(let name of ["phase","mode"])get(name).querySelectorAll("button").forEach((b,i)=>b.onclick=()=>{if(name==="phase")phase=i;else mode=i;render()});
function render(){
 const p=rec(),r=row(),bad=p.failures.includes("contact"),allbad=r.failures.length>0;
 pressed("matrix",selected);pressed("phase",phase);pressed("mode",mode);
 get("name").innerHTML=labels[selected>>1]+" · "+r.case[1]+' V　<span class="verdict '+(allbad?'fail':'')+'">'+(allbad?'本组拦截':'本组通过')+'</span>';
 get("jump").textContent=isNeg()?"对照正常短路 →":"对照短路负例 →";
 get("stats").innerHTML=say("接点峰值",fmt(p.peak_ma),"mA","10 ms 后 ≤ 5 mA",bad)+say("灯电流均值",fmt(p.crossing,2),"mA","20 ms · "+p.target.join("–")+" mA")+say("持续达标用时",fmt(p.onset_us,2),"µs","上限 20 ms")+say("末段纹波",fmt(p.ripple,2),"mA","电流峰峰值");
 get("why").className="explain"+(bad?" bad":"");
 get("why").textContent=bad?"灯电流落在目标范围内，但接点电流超过上限 "+fmt(p.peak_ma-5)+" mA。仅看灯光会漏掉这次故障。":allbad?"恢复阶段通过。先前短路阶段的接点超限仍计入本组结果。":"在 "+num(p.post)+" 个验收时段采样点中，接点电流均未超限。灯电流进入平均值窗口后保持到观察结束。";
 const complete=mode===1,contact=mode===2;
 get("total").textContent=complete?num(p.a.length)+" 个完整周期":"801 个插值点";
 get("ylabel").textContent=(contact?"接点电流绝对值":complete?"灯电流周期均值":"灯电流瞬时值")+" · mA";
 get("legend").innerHTML='<span><i style="background:#66e2cc"></i>'+(complete?"周期均值":contact?"接点电流":"灯电流")+'</span><span><i style="background:#f3b06a"></i>'+(complete?'目标区间':"变化时点")+'</span>';
 get("hint").textContent=complete?"移动光标逐周期读数。目标区间只约束周期均值。":contact?"这里展示切换初期。评分取 10 ms 后的全部采样点。":"移动光标查看切换前后 80 µs 的瞬时电流。评分采用完整周期均值。";
 const fs=p.at;
 get("proof").innerHTML="<p>手柄上拉 "+(isNeg()?"2.23 kΩ，比较门限同时调整":"4.93 kΩ")+"。故障和恢复各保持 20.25 ms，过渡结束后开始计时。接点峰值取电流绝对值。10 ms 前后的相邻采样分别是 "+fmt(fs[0]/1e9,7)+" 和 "+fmt(fs[1]/1e9,7)+" ms。</p><p>第 "+num(p.index+1)+" 个周期跨过 20 ms，其起止时刻为 "+fmt(p.t[p.index]/1e9,6)+" 和 "+fmt(p.t[p.index+1]/1e9,6)+" ms。前 200 µs 的末五个完整周期均值为 "+fmt(p.short,5)+" mA，末段均值为 "+fmt(p.late,5)+" mA。</p><p>两批原始时序一致。当前记录有 "+num(r.samples)+" 个采样点。</p><code>SHA-256 "+r.raw+"</code>";
 pos=complete?p.index:250;get("scrub").max=complete?p.a.length-1:800;draw()
}
const cv=get("graph"), track=get("scrub"); let coords=[];
function draw(){
 const p=rec(),dpr=Math.min(devicePixelRatio,2),w=cv.clientWidth,h=cv.clientHeight,c=cv.getContext("2d");
 cv.width=w*dpr;cv.height=h*dpr;c.scale(dpr,dpr);
 const all=mode===1,contact=mode===2,top=contact?6:250,max=all?20.25:75,min=all?0:-5,
 x=t=>37+(w-54)*(t-min)/(max-min),y=i=>13+(h-44)*(1-i/top),
 time=i=>all?(p.t[i]+p.t[i+1])/2e9:i/10-5, val=i=>all?p.a[i][0]/1e6:Math.abs(p.edge[contact?1:0][i])/1e3;
 function line(a,b,u,v,col){c.strokeStyle=col;c.beginPath();c.moveTo(a,b);c.lineTo(u,v);c.stroke()}
 c.font="11px ui-monospace,monospace";c.textAlign="right";c.fillStyle="#b9c9d8";
 for(let k=0;k<=top;k+=contact?1:50){line(37,y(k),w-17,y(k),"#29445b");c.fillText(k,30,y(k)+3)}
 c.textAlign="center";
 for(let t of (all?[0,5,10,15,20]:[0,20,40,60])){line(x(t),13,x(t),h-31,"#29445b");c.fillText(t,x(t),h-13)}
 c.textAlign="right";c.fillText(all?"ms":"µs",w-1,h-1);
 if(all){c.fillStyle="#efad603d";c.fillRect(37,y(p.target[1]),w-54,y(p.target[0])-y(p.target[1]));for(let k of p.target)line(37,y(k),w-17,y(k),"#f4b16f")}else line(x(0),13,x(0),h-31,"#f4b16f");
 coords=[];c.strokeStyle="#66e2cc";c.lineWidth=1.65;c.beginPath();
 for(let i=0;i<=+track.max;i++){const u=x(time(i));coords.push(u);if(i)c.lineTo(u,y(val(i)));else c.moveTo(u,y(val(i)))}
 c.stroke();c.lineWidth=1;c.setLineDash([3,3]);line(coords[pos],13,coords[pos],h-31,"#fff");c.setLineDash([]);
 c.fillStyle="#fff";c.beginPath();c.arc(coords[pos],y(val(pos)),4,0,Math.PI*2);c.fill();
 track.value=pos;get("readout").textContent=fmt(time(pos),all?4:1)+(all?" ms":" µs")+"  ·  "+fmt(val(pos))+" mA";
 track.setAttribute("aria-valuetext",get("readout").textContent)
}
track.oninput=()=>{pos=+track.value;draw()};
cv.onpointermove=e=>{const x=e.clientX-cv.getBoundingClientRect().left;let j=coords.findIndex(u=>u>=x);if(j<0)j=coords.length-1;if(j>0&&x-coords[j-1]<coords[j]-x)j--;if(j!==pos){pos=j;draw()}};
cv.onclick=cv.onpointermove;window.addEventListener("resize",draw);render()
</script></body></html>"""
