"""Local comparison matrix with trace selection and real branch coordinates."""

import json


def render(value):
    batch = value["batches"][0]
    rows = {}
    copper = {}
    for name, s in batch["sessions"].items():
        r = s["inspection"]
        m = r["start"]["measurement"]
        key = s["key"]
        for t in s["ledger"]:
            if t["name"] == "copper":
                copper[key] = t["reply"]
        rows[name] = dict(
            tools=[t["name"] for t in s["ledger"]],
            result=r["result"],
            before=m["limits"]["250"],
            taps=m["taps"],
            blocks=s["ledger"][0]["reply"]["no_new_copper"],
            change=r["after"]["delta"] if r["after"] else None,
        )
    arms = value["summary"]["batches"][0]["arms"]
    content = json.dumps([rows, copper, arms], separators=(",", ":"), allow_nan=False).replace(
        "<", "\\u003c"
    )
    return TEMPLATE.replace("__DATA__", content)


TEMPLATE = """<!DOCTYPE html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>一根取样线 · CopperLoop</title>
<style>
*{box-sizing:border-box}body{background:#f6f6f1;color:#1b3834;max-width:1330px;margin:auto;padding:28px 5vw;
font:15px/1.6 system-ui,sans-serif;font-variant-numeric:tabular-nums}
header{display:flex;justify-content:space-between;border-bottom:1px solid #9caeaa;
padding-bottom:14px;letter-spacing:1px;font:bold 13px monospace}
h1{margin:24px 0 6px;font-size:clamp(25px,3vw,34px);line-height:1.3}p,small{color:#4a665f}p{margin:6px 0 16px}
h2{margin:0 0 10px;font-size:18px}section{min-width:0;background:white;border:1px solid #d7dfdb;padding:20px;border-radius:13px}
.grid{display:grid;grid-template-columns:120px repeat(6,minmax(0,1fr)) 85px;gap:6px;align-items:center}
button{font:600 14px system-ui;border:none;cursor:pointer;padding:10px 3px;border-radius:6px;background:#e2f2eb;color:#14564a}
button.fail{background:#ffeddf;color:#8d3b18}button.review{color:#334668;background:#e6edfa}
button:hover{box-shadow:inset 0 0 0 2px #69827d}button[aria-pressed=true]{box-shadow:inset 0 0 0 2px #19403a;background:#164942;color:white}
.grid span,.grid b{text-align:center;font:600 14px ui-monospace,monospace}.grid strong{font-size:14px}
main{display:grid;grid-template-columns:1.12fr 1fr;gap:16px;margin:16px 0}
svg{width:100%;display:block;border-radius:9px;background:#0f312f}
small{font-size:13px;line-height:1.7;display:block;margin-top:10px}
dl{margin:0}dl div{display:flex;gap:8px;justify-content:space-between;border-bottom:1px solid #e7eae8;padding:7px 0}
dd{margin:0;font-weight:650}code{font:13px/1.8 monospace;color:#235749;background:#edf3ee;display:block;overflow-wrap:anywhere;padding:9px 12px;border-radius:6px}
#why{margin:12px 0;font-weight:600}
@media(max-width:860px){main{grid-template-columns:1fr}.grid{grid-template-columns:94px repeat(6,minmax(0,1fr)) 48px}section{padding:15px}}
@media(max-width:640px){body{padding:16px 3vw;font-size:14px}.grid{grid-template-columns:repeat(6,minmax(0,1fr));gap:5px}
.grid strong{grid-column:span 5}.grid b{text-align:right;grid-column:6;grid-row:var(--line)}
.grid .gap{display:none}button{font-size:12px;padding:10px 0}.grid span{font-size:12px}header{font-size:11px}}
@media(max-width:365px){button{font-size:11px}section{padding:11px}.grid{gap:4px}}
</style>
<header><span>COPPERLOOP / WIRE LAB</span>1.12.3</header>
<h1>只准改一根线，如何决定？</h1>
<p>六张已知工单，同一款笔座。两批反序试验结果一致。每格是一组程序的最终决定，点击查看接法与验收依据。</p>
<section><div class="grid" id="table"></div><small>正确数包含有证据的转人工。后两组各交付五张，转人工一张，均未重试。橙色表示交付超出本地预算。</small></section>
<main>
<section><h2 id="name"></h2>
<svg id="map" viewBox="0 0 540 240" aria-label="取样支路与工装区域" role="img"></svg>
<small id="caption"></small>
</section>
<section aria-live="polite"><h2 id="status"></h2>
<dl id="stats"></dl>
<p id="why"></p><code id="sequence"></code>
<small>图表展示验收端读数。调用记录反映程序实际查看过的内容。</small></section>
</main>
<small>250 mA 工况。表中偏差是两种接触假设、三档网格和两个起点的最大值。两侧独立极值可能来自不同工况，不直接相加。规则程序通过隔离的 MCP 会话提交，未运行付费模型。结果用于本地回归。</small>
<script>
const [rows,layouts,counts]=__DATA__,get=k=>document.getElementById(k);
const methods={keep:"原样交付",fixed:"固定改正端",meter:"测量选线",feedback:"允许重试"},jobs=Object.keys(layouts).sort();
const table=get("table");
function cell(tag,text,cls=""){let e=document.createElement(tag);e.className=cls;e.textContent=text;table.append(e);return e}
cell("span","","gap");jobs.forEach(k=>cell("span",k));cell("span","正确","gap");
function what(r){if(r.outcome==="review")return "复核";if(r.outcome==="outside")return "超支";return r.side==="plus"?"改正端":r.side==="minus"?"改负端":"保留"}
Object.entries(methods).forEach(([k,title],i)=>{
 cell("strong",title);
 jobs.forEach(j=>{const key=j+"-"+k,r=rows[key].result;let b=cell("button",what(r),r.correct?r.outcome:"fail");
 b.dataset.key=key;b.onclick=()=>update(key);b.setAttribute("aria-label",j+title+what(r))});
 cell("b",counts[k].correct+"/6").style.setProperty("--line",2*i+2);
});
function plot(key){
 const [job]=key.split("-"),r=rows[key],layout=layouts[job],side=r.change?.side;
 const x=a=>(a-1145000)*.0045,y=b=>(b-825000)*.0045;
 let html='<defs><pattern id="hatch" width="8" height="8" patternUnits="userSpaceOnUse"><path d="M-1 1L1 -1M0 8L8 0M7 9L9 7" stroke="#eebdb6" stroke-width="2"/></pattern></defs>';
 function draw(points,color,width,dash=""){
  html+='<polyline stroke="'+color+'" stroke-width="'+width+'" points="'+points.map(p=>x(p[0])+','+y(p[1])).join(" ")+'" fill="none" stroke-linecap="round" stroke-linejoin="round" stroke-dasharray="'+dash+'"/>'
 }
 function rect(bounds,fill){
   const [a,b,c,d]=bounds;
   html+='<rect x="'+x(a)+'" y="'+y(b)+'" width="'+(x(c)-x(a))+'" height="'+(y(d)-y(b))+'" rx="2" fill="'+fill+'"/>'
 }
 for(const t of layout.tracks){
  if(t.branch)continue;
  draw([t.a,t.b],"#718b78",t.width*.0045)
 }
 for(const r of Object.values(layout.pads))rect(r.bounds,"#d8c696");
 for(const v of layout.vias)html+='<circle cx="'+x(v.at[0])+'" cy="'+y(v.at[1])+'" r="10" fill="#123b37" stroke="#d8c696" stroke-width="6"/>';
 for(const branch of ["plus","minus"]){
  const points=layout.tracks.filter(t=>t.branch===branch);
  for(const t of points)draw([t.a,t.b],branch===side?"#e9e7d7":branch==="plus"?"#ffb264":"#87c6ee",branch===side?4:6,branch===side?"7 7":"");
 }
 r.blocks.forEach(t=>rect(t,"url(#hatch)"));
 if(side)draw(r.change.path,"#7aedd0",7);
 html+='<g fill="#fff" font-size="14"><text x="20" y="93">地回路</text><text x="174" y="93">R1</text><text x="394" y="97">负载端</text><text x="152" y="222">采样芯片侧</text></g>';
 get("map").innerHTML=html;
 get("caption").textContent=(side?"白色虚线是被拆下的支路，绿色为新铜。新增 "+(r.result.nm/1e6).toFixed(3)+" mm，"+r.result.bends+" 个折点。":"橙色与蓝色为两根原始取样线，未新增走线。")+(r.blocks.length?"斜线为本次工装占用区。":"")+" 仅示意顶层局部走线。";
}
function update(key){
 const [job,method]=key.split("-"),r=rows[key],z=r.result,b=r.before,f=n=>(n/1e6).toFixed(4)+" mA";
 document.querySelectorAll("button").forEach(b=>b.setAttribute("aria-pressed",String(b.dataset.key===key)));
 get("name").textContent=job+" · "+methods[method];
 plot(key);
 get("status").textContent=z.outcome==="review"?"证据成立 · 转人工":z.correct?"验收通过 · "+what(z):"交付超支";
 get("stats").innerHTML=[["铜偏差预算",f(b.copper_na)],["起始偏差",f(b.used_na)],["正侧单独最大偏差",f(r.taps.plus.used_na)],["负侧单独最大偏差",f(r.taps.minus.used_na)],["交付后最小余量",z.margin_na===null?"未交付":f(z.margin_na)]].map(([a,b])=>"<div><dt>"+a+"</dt><dd>"+b+"</dd></div>").join("");
 get("why").textContent=z.outcome==="review"?"两侧各有独立超支工况，单改一侧无法满足要求。":z.correct?(z.side?"交付的折线已重铺并复测。":"已满足预算，保留可以少改一根线。"):(z.side?"改动后仍有工况超过预算。":"当前接法超出允许偏差。");
 get("sequence").textContent=r.tools.join(" → ");
}
update("P05-meter");
</script></html>"""
