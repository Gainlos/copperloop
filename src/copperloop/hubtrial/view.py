"""Self-contained development report. All numeric views are built from the frozen record."""

import json

from ..hub import runner as controller
from . import board


def content(folder, policy, rows, summary, design, files=None):
    docs = controller.load(folder.parent / "v80")
    traces = {
        key: controller.inspect(docs, key, "original", "scanner-rearm")
        for key in ("earlier", "current")
    }
    observed = design["measured"]
    drawing = board.map_data(files, observed["summary"]) if files else None
    data = dict(
        traces=traces,
        summary=summary,
        trials=rows,
        orders=policy["arm_orders"],
        drawing=drawing,
        measured=observed,
        draft=design["draft"],
        window=design["window"],
        proof=policy["delivery"],
        guard=policy["guard"],
        checks=design["controls"],
    )
    return TEMPLATE.replace(
        "__HUB__", json.dumps(data, allow_nan=False, separators=(",", ":")).replace("<", "\\u003c")
    )


TEMPLATE = r"""<!doctype html>
<html lang="zh-CN"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'; img-src data:">
<title>第二路附件电源 · CopperLoop</title>
<style>
:root{--ink:#152c37;--teal:#086962;--dim:#546971;--rule:#d9e1de;--rust:#923d1d}
*{box-sizing:border-box}
body{margin:auto;padding:0 4vw 48px;max-width:1480px;background:#f5f6f2;color:var(--ink);
font:15px/1.62 system-ui,-apple-system,"PingFang SC",sans-serif;font-variant-numeric:tabular-nums}
header,.bar,.nav,.tabs,.key{display:flex;align-items:center;gap:10px;flex-wrap:wrap}
header{justify-content:space-between;padding:17px 0;border-bottom:1px solid #becbc8}
header strong{display:flex;align-items:center;gap:9px;font:700 17px system-ui;letter-spacing:-.4px}
header svg{width:34px;height:28px}
code,.unit,.id{font:600 12px/1.6 ui-monospace,monospace;letter-spacing:.3px}
.id{color:var(--teal);display:block;margin-bottom:7px;letter-spacing:1px}
h1,h2,h3,p{margin:0}
h1{font-size:clamp(28px,3vw,41px);line-height:1.24;letter-spacing:-1.2px}
h2{font-size:19px;line-height:1.4}
p{color:var(--dim);margin:7px 0 0}
.mast{padding:29px 0 24px;display:flex;justify-content:space-between;align-items:end;gap:14px;flex-wrap:wrap}
.warning{display:inline-flex;align-items:center;gap:7px;padding:6px 11px;border:1px solid #e7c8ad;background:#fff3e7;color:var(--rust);font-size:13px;font-weight:650;border-radius:5px}
main,.lower{display:grid;grid-template-columns:minmax(0,1.42fr) minmax(330px,1fr);gap:18px}
.lower{grid-template-columns:repeat(2,minmax(0,1fr));margin-top:18px}
section{border:1px solid var(--rule);border-radius:12px;padding:21px;background:white;min-width:0}
.bar{justify-content:space-between}
button,select{border:1px solid var(--rule);background:white;border-radius:6px;
 font:600 13px system-ui;cursor:pointer;padding:8px 11px;color:var(--ink);min-height:36px}
button[aria-pressed=true]{background:var(--ink);border-color:var(--ink);color:white}
button:hover,select:hover{outline:2px solid #85b9b0}button:focus-visible,select:focus-visible{outline:3px solid #25a596}
.tabs{gap:5px}.nav{margin:14px 0 10px;justify-content:space-between}
#map{display:block;width:100%;background:#0c2533;border-radius:8px;aspect-ratio:1.55}
#map text{font:600 .95px ui-monospace,monospace;fill:#fff4cf;paint-order:stroke;stroke:#0c2533;stroke-width:.28;stroke-linejoin:round}
.key{font-size:12px;gap:18px;color:var(--dim);margin-top:10px}
.key i{display:inline-block;width:11px;height:10px;margin-right:5px;border-radius:2px}
#partInfo{border-top:1px solid var(--rule);margin-top:13px;padding-top:13px;overflow-wrap:anywhere;font-size:14px}
#partInfo code{font-size:13px}
.total{font-weight:650;font-size:47px;letter-spacing:-2px;line-height:1.2}
#totalLine{display:flex;align-items:baseline;gap:10px;margin:17px 0 11px}
.scoreRow{padding:9px 0}
.track{height:7px;background:#edf1f0;border-radius:4px;overflow:hidden;margin-top:6px}
.track>i{display:block;height:100%;background:#79959f}
.independent .track>i{background:var(--teal)}
.independent strong{color:var(--teal)}
#rationale{margin:16px 0;padding:12px 14px;background:#f1f7f5;border-left:3px solid #26877a;font-size:14px;color:#24564e}
small{font-size:13px;color:var(--dim)}#phase{font-size:13px;margin-top:13px}
table{border-collapse:collapse;width:100%;text-align:right;font-size:14px;margin:14px 0}
th,td{padding:9px 3px;border-bottom:1px solid var(--rule)}
th{font-weight:550;color:var(--dim);font-size:13px}th:first-child,td:first-child{text-align:left}
td.hot{color:var(--rust);font-weight:bold}
#frameButtons{display:grid;gap:4px;grid-template-columns:repeat(8,minmax(0,1fr));margin-top:14px}
#frameButtons button{padding:6px 2px;font-family:ui-monospace,monospace}
#frameButtons button.issue[aria-pressed=false]{background:#fff1de;color:var(--rust);border-color:#c9784f}
.values{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:6px;margin:19px 0}
.values div{border-left:2px solid #b2cec7;padding-left:10px}
.values b{display:block;font-size:clamp(17px,2vw,21px);color:var(--teal)}
footer{font-size:13px;color:var(--dim);line-height:1.8;margin-top:20px;overflow-wrap:anywhere}
a{color:var(--teal);text-underline-offset:3px}#diagram[hidden]{display:none}
[hidden]{display:none!important}
#metrics{margin-top:18px}
@media(max-width:940px){main,.lower{grid-template-columns:1fr}.mast{padding:20px 0}header{padding:13px 0}}
@media(max-width:570px){body{padding:0 12px 25px;font-size:14px}section{padding:14px}main,.lower{gap:12px}
#map{aspect-ratio:1.15}.key{gap:9px}.nav{gap:6px}.total{font-size:37px}button,select{padding:7px 9px}
header .unit{font-size:11px}#frameButtons{grid-template-columns:repeat(5,minmax(0,1fr))}
th,td{font-size:12px}.values{gap:3px}.values div{padding-left:5px}.values small{font-size:11px}.values b{font-size:15px}}
</style>
</head><body>
<header><strong><svg viewBox="0 0 40 30" aria-hidden="true"><path d="M10 6H30A9 9 0 0 1 30 24H21M30 15H10A5 5 0 0 1 10 5" fill="none" stroke="#087266" stroke-width="3.5"/><circle cx="30" cy="15" r="3.8" fill="#ce7b36"/><circle cx="20" cy="24" r="3.8" fill="#ce7b36"/></svg>CopperLoop</strong><span class="unit">DW-HUB-200　/　v1.13.2</span></header>
<div class="mast"><div><h1>扩展坞的第二路附件电源</h1>
<p>公开开发题 · 八层板工程变更 · 同一交付的两批离线对照</p></div>
<div class="warning">△　保留 8 处孔距错误，未放行制造</div></div>
<main>
<section><span class="id">01　/　LAYOUT</span><div class="bar">
<h2>原板与新增支路</h2><span class="unit">71 × 67 mm</span></div>
<div id="diagram"><div class="nav"><div class="tabs" id="views">
<button data-zone="whole">整板</button><button data-zone="outlet">新支路</button><button data-zone="mcu">控制器</button></div>
<select aria-label="高亮器件" id="parts"></select></div>
<svg id="map" role="img" aria-label="基于固定工程坐标绘制的走线和焊盘示意"></svg>
<div class="key"><span><i style="background:#587587"></i>保留铜</span><span><i style="background:#269b8b"></i>新增铜</span><span><i style="background:#e59841"></i>所选信号</span></div>
<div id="partInfo" aria-live="polite"></div>
</div>
<p id="absent" hidden>报告未嵌入原板图形。本地生成时可通过 --project 指定已核验的工程目录。</p>
<div id="metrics" class="values"></div>
<small>投影合并了所有铜层，焊盘按外接轮廓示意。用于查看相对位置，不用于检查间距。</small>
</section>
<section>
<span class="id">02　/　PCBA-BENCH</span>
<div class="bar"><h2>公开评分</h2><div id="batches" class="tabs">
<button data-index="0">批次 1</button><button data-index="1">批次 2</button></div></div>
<div id="totalLine"><b id="total" class="total"></b><small>自有工程 / 1.00</small></div>
<div id="bars"></div><p id="phase"></p><p id="rationale" aria-live="polite"></p>
<small>每个程序运行在独立的无网络容器内。两次提交为同一款产品的同一个设计，未调用商业模型。评分未提供可归因的分项证据。</small>
<div class="values" id="receipts"></div>
</section>
</main>
<div class="lower">
<section><span class="id">03　/　KICAD</span>
<div class="bar"><h2>原生文件复核</h2><div class="tabs" id="versions"><button data-engine="0">9.0.8</button><button data-engine="1">10.0.8</button></div></div>
<table><thead><tr><th>工程</th><th>DRC 错误</th><th>开路</th><th>图板差异</th><th>警告¹</th></tr></thead><tbody id="checks"></tbody></table>
<small>¹ DRC 和 ERC 警告合计。所有结果来自保存后再覆铜的副本。</small>
<p id="checkNote"></p></section>
<section><span class="id">04　/　FIRMWARE</span><h2>哪一帧可以报告就绪？</h2>
<p>4 A 重新协商。选择帧号，对比接通前的残余电压与接通后的首次采样。</p>
<div id="frameButtons" aria-label="选择帧号"></div>
<div id="frameVals" class="values" aria-live="polite"></div>
<p id="frameNote"></p>
<small>这里回放控制器开发阶段的数字输入。每帧相隔 50 µs，不能证明实际供电能力。</small>
</section>
</div>
<footer>文件集合 SHA-256　<code id="signature"></code><br>
数据归属　<a href="https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench/tree/fbccbf2c5963aa622b4497722a574a8c49b25cec">hhhhhhejia / PCBA-Bench</a>
　<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>　公开基线经修改，增加附件支路、控制器和局部布线。仅供开发分析。</footer>
<script>
const D=__HUB__, get=id=>document.getElementById(id);
const html=(id,s)=>get(id).innerHTML=s;
const txt=(id,s)=>get(id).textContent=s;
const values=(id,pairs)=>html(id,pairs.map(([label,value])=>'<div><small>'+label+'</small><b>'+value+'</b></div>').join(''));
function choose(id,key,v){get(id).querySelectorAll('button').forEach(b=>b.setAttribute('aria-pressed',String(b.dataset[key]===String(v))))}
function bind(id,key,fn){get(id).querySelectorAll('button').forEach(b=>b.onclick=()=>fn(b.dataset[key]))}
const labels={noop:'空提交',independent:'自有工程',reference:'作者参考'};
const score=x=>x===null?'缺失':x.toFixed(2);
function batch(i){
 choose('batches','index',i);
 const block=D.summary.batches[i], scores=block.rewards;
 txt('total',score(scores.independent));
 html('bars',Object.keys(labels).map(k=>{
 const row=D.trials[(Number(i)+1)+'-'+k];
 return '<div class="scoreRow '+k+'"><div class="bar"><strong>'+labels[k]+'</strong><small>'+(row.elapsed_ms/1000).toFixed(1)+' s　'+score(scores[k])+'</small></div><div class="track"><i style="width:'+((scores[k]??0)*100)+'%"></i></div></div>'}).join(''));
 txt('phase','执行顺序　'+D.orders[i].map(k=>labels[k]).join(' → '));
 txt('rationale',block.interpretable?(D.summary.repeated?'两批结果相同，空提交和参考解均符合预期。':'本批控制组有效。另一个批次未复现同样的结果。'):'本批数据不足，无法解释自有工程得分。');
}
function engine(i){
 choose('versions','engine',i);
 const count=r=>Object.values(r).reduce((x,y)=>x+y,0);
 html('checks',[['原板',D.measured.base[i]],['首版',D.draft[i]],['修订',D.measured.submitted[i]]].map(([name,row])=>'<tr><td>'+name+'</td>'+[row.errors.length,row.opens,row.parity,count(row.erc.warning)+count(row.drc.warning)].map((v,k)=>'<td class="'+(v&&k<3?'hot':'')+'">'+v+'</td>').join('')+'</tr>').join(''));
 txt('checkNote',i==0?'首版虽已接通，仍有 6 处器件庭院重叠。修订版消除了这些重叠。':'J1 和 J2 的定位孔间距读数为 0.1944 mm，低于 0.25 mm 规则。8 条错误与原版逐项一致。');
}
function frame(i){
 choose('frameButtons','frame',i);
 const a=D.traces.earlier[i],b=D.traces.current[i],r=x=>x.observed.reported?'就绪':'未就绪';
 values('frameVals',[['时刻',b.time_us+' µs'],['修订前',r(a)],['修订后',r(b)]]);
 txt('frameNote',a.faults.length?'刚发出接通命令，旧读数仍在目标电压范围内。修订版等待新采样。':i==13?'接通后的第一次新采样已到达，两版现在都报就绪。':'两版在这一帧给出相同的就绪状态。可对比第 12、13 帧。');
}
const ranges={whole:[42,30,77,71],outlet:[76,31,41,19],mcu:[54,62,24,19]};
let zone='outlet';
function draw(view){
 zone=view;
 choose('views','zone',view);
 const map=get('map'),key=get('parts').value,item=D.drawing.items[key];
 const active=D.drawing.parts.find(row=>row[0]===key);
 const signals=new Set(active[4].map(p=>p[4]).filter(n=>n!=='GND'&&n!=='SYS5'&&n!=='VDD3V3'));
 map.setAttribute('viewBox',ranges[view].join(' '));
 let markup='<defs><pattern id="points" width="2.5" height="2.5" patternUnits="userSpaceOnUse"><circle cx="1" cy="1" r=".06" fill="#2e4f5f"/></pattern></defs>';
 markup+='<rect x="45" y="32" width="71" height="67" rx=".3" stroke="#689498" stroke-width=".16" fill="url(#points)"/>';
 const stroke=(net,added)=>signals.has(net)?'#ffb861':added?'#59cfbc':'#466879';
 for(const [x,y,u,v,w,layer,net,added] of D.drawing.segment){
    markup+='<path d="M'+x+' '+y+'L'+u+' '+v+'" stroke="'+stroke(net,added)+'" stroke-opacity="'+(added?1:.65)+'" stroke-width="'+w+'" stroke-linecap="round"><title>'+net+' · '+layer+'</title></path>';
 }
 for(const [x,y,w,net,added] of D.drawing.via){
   markup+='<circle cx="'+x+'" cy="'+y+'" r="'+(w/2-.065)+'" stroke="'+stroke(net,added)+'" stroke-width=".14" fill="#0c2533"/>';
 }
 for(const [ref,x,y,added,pads] of D.drawing.parts){
   markup+='<g>';
   for(const [px,py,w,h,net,n,shape] of pads){
     const fill=ref===key?'#ffe6b5':signals.has(net)?'#ffb861':added?'#99e1cc':'#7997a3';
     markup+='<rect x="'+(px-w/2)+'" y="'+(py-h/2)+'" width="'+w+'" height="'+h+'" fill="'+fill+'" rx="'+(shape==='circle'?w/2:.09)+'"><title>'+ref+'.'+n+' · '+net+'</title></rect>';
   }
   markup+='</g>';
 }
 const [ref,x,y,_,pads]=active;
 const xs=pads.map(p=>p[0]),ys=pads.map(p=>p[1]),rx=Math.min(...xs)-1.17,ry=Math.min(...ys)-1.1;
 if(view!=='mcu')markup+='<rect x="'+rx+'" y="'+ry+'" width="'+(Math.max(...xs)-rx+1.17)+'" height="'+(Math.max(...ys)-ry+1.1)+'" rx=".35" fill="none" stroke="#ffe2a4" stroke-width=".13" stroke-dasharray=".3 .18"/>';
 const spots=view==='mcu'?[['U5',65,72],['PB4 – PB6',64.75,66.1]]:view==='outlet'?[['U13',83.5,40],['U12',89,40],['U11',100,42],['J7',110.8,35.9]]:[['U5',65,72],['J6',109,52.5],['J7',110.8,35.9],['U11',100,42]];
 for(const [label,x,y] of spots)markup+='<text x="'+x+'" y="'+y+'" text-anchor="middle" dominant-baseline="central">'+label+'</text>';
 map.innerHTML=markup;
 txt('partInfo',ref+'　'+item.mpn+'　·　'+pads.map(p=>p[5]+' '+p[4]).join('　'));
}
const stats=D.measured.summary;
values('metrics',[['原元件',stats.untouched],['新增元件','+'+stats.new],['引脚连接',stats.connections]]);
values('receipts',[['文件数',Object.keys(stats.files).length],['Gerber 层',D.measured.submitted[0].gerbers.length],['篡改反例',Object.keys(D.checks).length+D.guard.rejected.length]]);
html('frameButtons',D.traces.current.map((r,i)=>'<button class="'+(D.traces.earlier[i].faults.length?'issue':'')+'" data-frame="'+i+'">'+i+'</button>').join(''));
bind('frameButtons','frame',frame);bind('versions','engine',engine);bind('batches','index',batch);
if(D.drawing){
 html('parts',Object.keys(D.drawing.items).map(k=>'<option value="'+k+'">'+k+'</option>').join(''));
 get('parts').value='U11';
 get('parts').onchange=()=>draw(zone==='mcu'?'outlet':zone);
 bind('views','zone',draw);draw(zone);
}else{get('diagram').hidden=true;get('absent').hidden=false}
frame(12);engine(0);batch(0);txt('signature',D.proof);
</script>
</body></html>"""
