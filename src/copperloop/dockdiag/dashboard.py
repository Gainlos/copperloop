"""Single-file report with locally simulated end voltages and timing margins."""

import json
from html import escape

from . import transient


def render(data):
    s = data["summary"]
    groups = s["environment"]["by_mode"]
    env = []
    for k, title in [("default", "原配置"), ("scratch", "临时目录")]:
        row = groups[k]
        hint = "、".join(escape(x) for x in row["hints"] or []) or "没有命中原有关键词"
        env.append(f"<div><small>{title}</small><b>{row['score']}</b><span>{hint}</span></div>")
    records = json.dumps(transient.score(data["spice"]["measured"]), separators=(",", ":"))
    return BODY + "".join(env) + FORM + records + CONTROLS


BODY = """<!doctype html><html lang="zh-CN">
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CopperLoop / 笔座诊断</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f2f2ee;color:#153537;font:15px/1.6 system-ui,sans-serif}
main{width:min(1100px,93%);margin:24px auto}
header,.line,.phase{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
header{font:600 13px monospace;letter-spacing:1px;border-bottom:1px solid #aabfba;padding:8px 0 15px;color:#0f655c}
h1{font-size:clamp(25px,3.2vw,37px);line-height:1.25;margin:19px 0 7px}h2{font-size:19px;margin:0}
p,footer{font-size:14px;color:#465d60;margin:8px 0 14px}.box{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:12px 0}
.box>div,section{background:white;border-radius:8px;padding:18px 23px;border:1px solid #d0d9d4}
.box>div{display:grid;grid-template-columns:auto 1fr;gap:3px 19px;align-items:center}.box b{font:600 30px monospace;grid-column:1;grid-row:1 / span 2;color:#14594d}
small{font-size:13px;color:#4a6366}span{font-size:14px;overflow-wrap:anywhere}.controls{display:grid;grid-template-columns:repeat(4,1fr);gap:14px;margin:8px 0 15px}
label{font-size:14px;color:#415e61}
select{display:block;width:100%;border-radius:5px;border:1px solid #abbdb7;background:#fff;color:#153537;font:inherit;margin-top:5px;min-height:36px;padding:0 8px}
#grid{display:grid;grid-template-columns:104px repeat(3,1fr);gap:5px;align-items:stretch;text-align:center}
#grid strong{font:600 17px monospace}#grid>div{padding:5px 2px}#grid .cell{border-radius:4px;display:flex;flex-wrap:wrap;gap:3px 10px;justify-content:center;align-items:center;padding:10px}
.good{color:#0d564b;background:#ddf1ea}.bad{color:#8e3b18;background:#ffe4d3}
#grid span{font-size:13px}.summary{color:#fff;background:#143d3e;padding:14px 17px;border-radius:6px;margin:15px 0 0}
section+section{margin-top:12px}input{width:100%;accent-color:#126954;margin:12px 0 4px}
output{font:600 15px monospace}#timing{padding:10px;border-radius:5px;text-align:center;font-weight:600}
footer{margin:13px 0 22px}p:last-child{margin-bottom:0}
@media(max-width:730px){.box{grid-template-columns:1fr}.controls{grid-template-columns:1fr 1fr}
section,.box>div{padding:14px}#grid{grid-template-columns:67px repeat(3,minmax(0,1fr));gap:3px}#grid strong{font-size:14px}
#grid .cell{padding:9px 2px;flex-direction:column}#grid span{font-size:12px}.summary{padding:12px}header{font-size:11px}}
@media(max-width:360px){#grid{grid-template-columns:52px repeat(3,minmax(0,1fr))}#grid strong{font-size:12px}small{font-size:12px}.box>div{gap:6px}}
</style>
<main><header><div>COPPERLOOP / DOCK</div>1.11.1</header>
<h1>告警消失后，得分没变</h1>
<p>外部终评只改变评分进程的配置目录。两侧空提交 0 分，参考解 1 分。下方各有一份同一设计的分数。</p>
<div class="box">"""

FORM = """</div>
<section><div class="line"><h2>电源响应前，电容能撑多久？</h2><small>本地假设 · 216 组场景</small></div>
<p>单元格给出调节器尚未响应时的端电压，单位为 V。行表示有效电容占标称 67 µF 的比例，列为等效延迟。要求范围 3.135 至 3.465 V。</p>
<div class="controls">
<label>电源<select id="source"><option value="3650">3.65 V</option><option value="3850">3.85 V</option><option value="4200">4.20 V</option></select></label>
<label>线缆电阻<select id="cable"><option value="550">550 mΩ</option><option value="200">200 mΩ</option></select></label>
<label>温度<select id="temp"><option value="65">65 °C</option><option value="25">25 °C</option></select></label>
<label>电流变化<select id="sw"><option value="25">25 → 250 mA</option><option value="250">250 → 25 mA</option></select></label></div>
<div id="grid"></div><div class="summary" id="limit" aria-live="polite"></div>
<p>48 组越界。电荷守恒和 ngspice 的两档步长判定一致。这些条件共用同一电路。实际有效容量和环路延迟还没有实测。</p></section>
<section><div class="line"><h2>3 ms 内完成一次完整采样</h2><output for="stable" id="stamp"></output></div>
<input id="stable" type="range" aria-label="稳定时刻，微秒" min="2000" max="2600" value="2350" step="1">
<div class="phase"><small>2,000 µs</small><small>2,600 µs</small></div><div id="timing"></div>
<p>连续积分、起始相位任意，标称 3300 次/秒。稳定后最多等一个周期，再用一个周期完成采集。未计主机轮询和传输。</p></section>
<footer>已知公开题 · 供电和计时检查独立于上游终评。只能说明假设条件下的裕量，不能据此定位扣分或验证实物。</footer>
</main>
<script>const rows="""

CONTROLS = """;
const el=id=>document.getElementById(id),val=id=>Number(el(id).value);
function update(){
 const group=rows.filter(r=>r.source_mv===val("source")&&r.cable_mohm===val("cable")&&r.temp_c===val("temp")&&r.old_ma===val("sw"));
 const grid=el("grid");grid.replaceChildren();
 function add(text){const d=document.createElement("div");d.textContent=text;grid.append(d);return d}
 ["容量","5 µs","10 µs","20 µs"].forEach(add);
 for(const pct of [25,50,100]){
  add(pct+"%");
  for(const delay of [5,10,20]){
   const r=group.find(x=>x.effective_pct===pct&&x.delay_us===delay);
   const cell=add(""),v=document.createElement("strong"),s=document.createElement("span");
   v.textContent=(r.end_mv/1000).toFixed(4);s.textContent=r.within?"范围内":"越界";
   cell.className="cell "+(r.within?"good":"bad");cell.append(v,s);
  }
 }
 const edge=group.find(x=>x.effective_pct===50);
 el("limit").textContent="有效容量为一半时，允许的最大等效延迟约为 "+edge.limit_us.toFixed(3)+" µs。";
}
document.querySelectorAll("select").forEach(s=>s.onchange=update);update();
function clock(){
 const t=val("stable"),a=3000-t-2e6/3300,b=3000-t-2e6/2970;
 el("stamp").textContent="稳定时刻 "+t+" µs";
 const show=n=>(n<0?"超时风险 ":"余量 ")+Math.abs(n).toFixed(2)+" µs";
 el("timing").className=b<0?"bad":"good";
 el("timing").textContent="标称速率"+show(a)+"　·　速率减慢 10% 时"+show(b);
}
el("stable").oninput=clock;clock();
</script></html>"""
