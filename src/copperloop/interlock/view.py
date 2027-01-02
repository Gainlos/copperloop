"""Logic analyzer with a shared frame cursor. No external assets."""

import json

from ..biaslab.cases import cases
from . import observe

TRACKS = ("no_fault", "above", "below", "write", "ack", "enable", "latch", "scan")


def encode(records, curves):
    traces = {}
    for name, raw in records["rows"].items():
        events = observe.check(name, raw, curves)
        stream = observe.unpack(raw, events["frames"])
        tracks = {k: [] for k in TRACKS}
        for i in range(events["frames"]):
            frame = observe.fields(stream, i)
            for k in TRACKS:
                value = int(frame[k])
                if not tracks[k] or tracks[k][-1][1] != value:
                    tracks[k].append([i, value])
        traces[name] = dict(events=events, tracks=tracks)
    return dict(traces=traces, cases=cases())


def present(records, curves):
    return PAGE.replace("__DATA__", json.dumps(encode(records, curves), separators=(",", ":")))


PAGE = r"""<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>短路恢复时序 · CopperLoop</title>
<style>
*{box-sizing:border-box}body{margin:0 auto;max-width:1220px;padding:22px 4vw 40px;background:#f6f7f4;color:#18353a;
font:15px/1.55 system-ui,-apple-system,"PingFang SC",sans-serif;font-variant-numeric:tabular-nums}
header,.bar,nav,.pick,.foot{display:flex;align-items:center;flex-wrap:wrap;justify-content:space-between;gap:10px}
header{border-bottom:1px solid #b9c8c5;padding-bottom:14px}
code,.eyebrow{font:600 12px/1.5 ui-monospace,monospace;color:#146856}
h1{font-size:clamp(25px,3.7vw,37px);line-height:1.2;margin:25px 0 10px;letter-spacing:-1px}
p{color:#47646a;margin:6px 0 15px}.muted,small{font-size:13px;color:#577075}
nav{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:8px;margin:20px 0}
button,select{color:inherit;font:600 14px system-ui;border:1px solid #c7d4d0;border-radius:6px;padding:9px;background:white;cursor:pointer}
button:hover,select:hover{border-color:#116d62}button:focus-visible{outline:3px solid #219d8a}
nav button{text-align:left;padding:11px 14px}
nav button b{display:block;font:650 20px/1.4 ui-monospace,monospace;margin-top:8px}
nav button small{font-size:11px;display:block;margin-top:4px}
nav button[aria-pressed=true]{background:#16413c;color:#fff;border-color:#16413c}
nav button[aria-pressed=true] small{color:#a5d9cc}
nav button:last-child[aria-pressed=true]{background:#823b22;border-color:#823b22}
nav button:last-child[aria-pressed=true] small{color:#f8d8ba}
section{padding:20px;background:#fff;border-radius:10px;border:1px solid #d5e2dd}
#info{margin:0 0 4px;font-size:18px;color:#143c3d}
.pick{justify-content:flex-start}select{max-width:100%}
#outcome{padding:11px 15px;color:#176155;background:#edf6f0;border-left:3px solid #178868;border-radius:2px;margin-top:16px}
#outcome.risk{color:#7d3c1e;background:#fff3e8;border-color:#bf6936}
.scope{border-radius:8px;background:#102d33;color:#cbe4dc;padding:14px 14px 18px;margin:16px 0 12px}
.scope .bar{font:600 12px ui-monospace,monospace;color:#9ccec3;padding-bottom:8px}
.line{display:grid;grid-template-columns:120px 1fr 32px;align-items:center;gap:9px;min-height:34px;border-bottom:1px solid #23434a}
.line svg{width:100%;height:33px;display:block;cursor:crosshair}
.line b{font:600 13px ui-monospace,monospace;text-align:right;color:#f7c27c}
.line span{font-size:13px;font-weight:550}
input{width:100%;accent-color:#148475;cursor:ew-resize}
.cursor{display:grid;grid-template-columns:36px 1fr 36px;align-items:center;gap:13px}
#events{display:flex;gap:6px;flex-wrap:wrap;margin:11px 0 5px}
#events button{font-size:12px;background:#f3f7f6;border-color:#d9e7e2}
.foot{margin-top:18px;align-items:start;display:grid;grid-template-columns:1fr 1fr;gap:20px}
.foot p{margin:4px 0;font-size:14px}
a{color:#126655}
@media(max-width:850px){nav{grid-template-columns:repeat(3,minmax(0,1fr))}}
@media(max-width:570px){body{padding:14px 12px}nav{grid-template-columns:repeat(2,minmax(0,1fr));gap:5px}
nav button{padding:8px 10px;font-size:13px}nav button b{font-size:17px;margin:3px 0 0}section{padding:12px}
.scope{padding:10px}.line{grid-template-columns:84px minmax(0,1fr) 18px;gap:6px}.line span{font-size:12px}
.foot{grid-template-columns:1fr;gap:8px}.pick{gap:6px}#info{font-size:16px}.scope .bar{font-size:11px}}
</style></head><body>
<header><strong>▣　CopperLoop</strong><code>ARM / DW-HUB　1.14.1</code></header>
<h1>最后一帧看不出的误复电</h1>
<p>短路持续时，若强制两路检测信号同时为高，控制器会短暂重新使能。即使最后再次关闭，也要记录这次错误动作。</p>
<nav id="arms" aria-label="选择写入条件"></nav>
<section>
<div class="bar"><div><h2 id="info"></h2><small id="subtitle"></small></div>
<div class="pick"><label for="cases">工况</label><select id="cases"></select></div></div>
<div id="outcome" aria-live="polite"></div>
<div class="scope"><div class="bar"><span id="time"></span><span id="cursor"></span></div><div id="signals"></div></div>
<div class="cursor"><button id="left" aria-label="前一帧">−</button><input id="tick" aria-label="定位帧" type="range" min="0" step="1"><button id="right" aria-label="后一帧">+</button></div>
<div id="events"></div>
<small>横轴为仿真时间，每帧 50 µs。点击轨迹或事件定位。最右列为当前帧读数。写入行表示已完成的序号，确认脉冲只持续一帧。</small>
</section>
<div class="foot">
<div><strong>如何比较</strong><p>前四组使用同一支路的 36 种条件。第一组直接注入允许恢复的逻辑，第二组在相同时间改用电压决定的逻辑。后两组改变发起时机。</p></div>
<div><strong>证据边界</strong><p>后两组持续短路，分别使用正常信号与人为卡高。模拟器回放编译后固件，关断区间使用离线仿真波形。使能指令不代表实际供电或安全指标。</p></div>
</div>
<p class="muted">同一产品，150 次会话，109,404 帧。数据源为修改后的 <a href="https://huggingface.co/datasets/hhhhhhejia/PCBA-Bench/tree/fbccbf2c5963aa622b4497722a574a8c49b25cec">PCBA-Bench 公开扩展坞</a>，<a href="https://creativecommons.org/licenses/by/4.0/">CC BY 4.0</a>。未使用上游分项评分。</p>
<script>
const D=__DATA__,get=k=>document.getElementById(k),labels={direct:'理想输入',early:'立即写入',delayed:'延时写入',observe:'连续三帧',persistent:'持续短路',stuck:'检测卡高'};
const names={no_fault:'故障脚正常',above:'高于下限',below:'低于上限',write:'写入序号',ack:'确认脉冲',enable:'第二路使能',latch:'软件锁断',scan:'扫描器使能'};
let key,last,selection,tracks;
const fmt=i=>(i*.05).toFixed(2)+' ms';
const set=(k,v)=>get(k).textContent=v;
function clamp(n){return Math.max(0,Math.min(last,Math.round(n)))}
function draw(n){
 n=clamp(n);get('tick').value=n;set('time','0 ─ '+fmt(last));set('cursor','#'+n+'　'+fmt(n));
 for(const [track,changes] of Object.entries(tracks)){
  const now=changes.filter(([t])=>t<=n).at(-1)[1];
  const row=get('signal-'+track);
  row.querySelector('b').textContent=now;
  row.querySelector('line').setAttribute('x1',1000*n/last);
  row.querySelector('line').setAttribute('x2',1000*n/last);
 }
}
function change(){
 key=get('cases').value;
 const record=D.traces[key], e=record.events,c=D.cases[e.index],fault=['stuck','persistent'].includes(e.mode);
 tracks=record.tracks;last=e.frames-1;get('tick').max=last;
 set('info',labels[e.mode]+'　·　'+(fault?'保持 1 Ω 短路':'10 ms 时解除短路'));
 set('subtitle',fault?'模拟故障延迟 '+(e.delay_us/1000)+' ms':(c.mv/1000)+' V　'+c.leak_ua+' µA　总电容 '+(c.percent/100+c.extra_nf/1000).toFixed(1)+' µF');
 get('outcome').className=e.risk.length?'risk':'';
 let note=e.risk.length?'第 '+e.risk[0]+' 帧误使能，到第 '+e.trips[1]+' 帧才再次锁断。':
 fault?'短路仍在，控制器拒绝恢复。':e.accepted.length?'解除后 '+(e.latency_us/1000).toFixed(2)+' ms 接受写入并使能第二路。':
 e.writes.length===1?'未出现连续三帧允许恢复的信号，没有发出新写入。':'新写入被拒绝。相同序号不会在电压变化后自动重试。';
 set('outcome',note);
 get('signals').replaceChildren();
 for(const [track,changes] of Object.entries(tracks)){
  const row=document.createElement('div');row.className='line';row.id='signal-'+track;
  const y=v=>27-v*(track==='write'?10:20);
  let path='M0 '+y(changes[0][1]);
  for(const [t,value] of changes.slice(1))path+='H'+(1000*t/last)+'V'+y(value);
  path+='H1000';
  const color=track==='enable'&&e.risk.length?'#ffb577':'#65dbbb';
  row.innerHTML='<span>'+names[track]+'</span><svg viewBox="0 0 1000 34" preserveAspectRatio="none" role="img" aria-label="'+names[track]+'"><path fill="none" stroke="'+color+'" stroke-width="1.7" vector-effect="non-scaling-stroke" d="'+path+'"/><line y1="0" y2="34" stroke="#f6ba67" stroke-width="1.5" vector-effect="non-scaling-stroke"/></svg><b></b>';
  row.querySelector('svg').onclick=ev=>{let r=ev.currentTarget.getBoundingClientRect();draw((ev.clientX-r.left)/r.width*last)};
  get('signals').append(row);
 }
 const times=[[20,'短路'],[e.trips[0],'锁断'],[e.writes[0],'早写']];
 if(!fault)times.push([200,'解除']);
 if(e.writes.length>1)times.push([e.writes[1],e.risk.length?'误使能':'新写入']);
 if(e.trips.length>1)times.push([e.trips[1],'再次锁断']);
 times.push([last,'结束']);get('events').replaceChildren();
 for(const [t,label] of times){const b=document.createElement('button');b.textContent=label+' '+fmt(t);b.onclick=()=>draw(t);get('events').append(b)}
 draw(e.writes[1]??last);
}
function arm(mode){
 const old=key?.split('-')[1];
 selection=mode;get('cases').replaceChildren();
 for(const button of get('arms').children)button.setAttribute('aria-pressed',String(button.dataset.arm===mode));
 for(const id of Object.keys(D.traces).filter(k=>k.startsWith(mode+'-')).sort((a,b)=>Number(a.split('-')[1])-Number(b.split('-')[1]))){
  const ev=D.traces[id].events;
  const o=new Option(id.startsWith('stuck')||id.startsWith('persistent')?ev.delay_us/1000+' ms':'#'+ev.index,id);
  get('cases').add(o);
 }
 if(old&&D.traces[mode+'-'+old])get('cases').value=mode+'-'+old;
 else if(mode==='stuck'||mode==='persistent')get('cases').value=mode+'-150';
 change();
}
for(const [mode,label] of Object.entries(labels)){
 const rows=Object.values(D.traces).map(x=>x.events).filter(x=>x.mode===mode);
 const risk=mode==='stuck'||mode==='persistent';
 const count=rows.filter(r=>r[risk?'risk':'accepted'].length).length;
 const btn=document.createElement('button');btn.dataset.arm=mode;
 btn.innerHTML=label+'<b>'+count+' / '+rows.length+'</b><small>'+(risk?'误使能':'接受写入')+'</small>';
 btn.onclick=()=>arm(mode);get('arms').append(btn);
}
get('cases').onchange=change;get('tick').oninput=e=>draw(+e.target.value);
get('left').onclick=()=>draw(+get('tick').value-1);get('right').onclick=()=>draw(+get('tick').value+1);
arm('stuck');
</script></body></html>"""
