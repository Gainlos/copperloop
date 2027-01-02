"""Self-contained design explorer. Each table cell comes from the same public enumeration."""

import json
from collections import defaultdict
from itertools import product

from ..blind.workorder import canonical
from ..transferlab.contract import need
from . import archive, behavior, orders, reference

AXES = (behavior.DIVIDERS, behavior.DIVIDERS, behavior.FEEDBACK, behavior.PULLUPS)
FIELDS = ("high", "low", "rise", "fall", "window", "sink", "common_mode", "steps")


def table(grid):
    data = reference.study(raw=True)
    rows = data.pop("rows")
    need(canonical(grid) == canonical(data), "table_replay")
    arrays = defaultdict(list)
    flags = defaultdict(list)
    choices = list(product(*AXES))
    for r in rows:
        load = r["load_k"]
        row = arrays[load]
        need(choices[len(row)] == tuple(r["parts_k"]), "table_order")
        b = r["bounds"]
        row.append(
            [
                round(v, 9)
                for v in (
                    b["high"][0],
                    b["low"][1],
                    *b["rise"],
                    *b["fall"],
                    *b["window"],
                    b["sink_ma"][1],
                )
            ]
        )
        for tag, (k, limit) in orders.FIXTURES.items():
            if k == load:
                bad = set(r["failed_except_sink"])
                peak = b["sink_ma"][1]
                if abs(peak - limit) < 1e-10:
                    detail = behavior.assess([orders.TARGET, *r["parts_k"]], load, limit)
                    bad = {m for m, v in detail["checks"].items() if not v}
                elif peak > limit:
                    bad.add("sink")
                flags[tag].append(sum(1 << FIELDS.index(name) for name in bad))
    for k, targets in orders.ORDERS.items():
        total = sum(all(flags[t][i] == 0 for t in targets) for i in range(len(choices)))
        need(total == grid["orders"][orders.MAP[k]]["passed"], "table_totals")
    return dict(axes=AXES, arrays=dict(arrays), flags=dict(flags))


def payload(report, grid):
    summaries = {}
    for name, labels in orders.ORDERS.items():
        plans = {}
        for mode in orders.MODES:
            row = report["rows"][name + "/" + mode]
            plans[mode] = dict(
                status=row["status"],
                parts=row["design"][1:] if "design" in row else None,
                ref=row.get("submitted"),
                units=row["units"],
            )
        summaries[name] = dict(
            loads=labels, plans=plans, total=grid["orders"][orders.MAP[name]]["passed"]
        )
    return dict(
        **table(grid),
        orders=summaries,
        fixtures=orders.FIXTURES,
        totals=report["totals"],
        best=grid["fixed_solution"]["maximum"],
    )


def save(folder, out):
    report, _, grid = archive.verified(folder)
    need(report["totals"]["calibrated"], "unconfirmed")
    raw = json.dumps(
        payload(report, grid), ensure_ascii=True, allow_nan=False, separators=(",", ":")
    )
    with out.open("x", encoding="utf-8") as f:
        f.write(
            HTML.replace("__STYLE__", CSS)
            .replace("__SCRIPT__", JS)
            .replace("__JSON__", raw.replace("<", "\\u003c"))
        )
    return report["totals"]


HTML = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>开漏比较器 · CopperLoop</title>
<meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'">
<style>__STYLE__</style>
<main><header><b><span class="chip">▥</span> CopperLoop</b><span>1.8.0　/　电路选型</span></header>
<h1>更换比较器，保留原来的触发窗口</h1>
<p>TLV7031DBVR → TLV7041DBVR　·　推挽改开漏，检查同一份物料能否满足所有接收端。</p>
<nav id="jobs" aria-label="工单"></nav>
<div class="board">
<section>
<div class="row"><h2 id="title"></h2><small>单位 kΩ</small></div>
<svg viewBox="0 0 340 196" role="img" aria-label="反相比较器的电阻分压、反馈和可选上拉">
<g fill="none" stroke="#31566a" stroke-width="2" stroke-linejoin="round">
<path d="M52 20V32H45V62H59V32H52M52 62V96H44V126H60V96H52M52 126V148H42M52 148H62M45 153H59M49 158H55M52 78H148M148 53L148 130L214 92Z M148 107H98M214 92H316M52 78H85V171H152V164H190V178H152V171 M190 171H263V92"/>
<path id="link" d="M263 92V62H256V32H270V62H263M263 32V20" stroke="#c06130"/>
</g>
<g fill="#31566a"><circle cx="85" cy="78" r="3.5"/><circle cx="52" cy="78" r="3.5"/><circle cx="263" cy="92" r="3.5"/>
<text x="38" y="15">VDD</text><text x="249" y="15">VDD</text>
<text x="97" y="70">REF</text><text x="87" y="121">SENSE</text><text x="286" y="84">OUT</text>
<text x="155" y="82">+</text><text x="155" y="111">−</text><text x="174" y="96">U1</text>
<text id="r1" x="68" y="51"></text><text x="37" y="108" text-anchor="end">R2</text><text id="r2" x="37" y="123" text-anchor="end"></text><text id="r3" x="148" y="155"></text>
<text id="r4" x="247" y="51" text-anchor="end" fill="#a04319"></text>
</g></svg>
<div class="parts" id="parts"></div>
<div class="row actions"><button id="reset">恢复初稿阻值</button><button id="download">导出选型 JSON ↓</button></div>
<div id="selection"></div>
</section>
<section>
<div class="row"><h2>负载与约束</h2><strong id="result"></strong></div>
<p class="small" id="count"></p>
<div id="loads"></div>
<div id="legend"><i></i> 合格区间　<em></em> 当前范围　<span>●</span> 越界</div>
<div id="hint" aria-live="polite"></div>
</section>
</div>
<section class="history"><div class="row"><h2>已封存的交付</h2><small>点击有交付的策略，载入其阻值</small></div><div id="plans"></div>
<div id="history"></div>
</section>
<details><summary>如何理解这些结果</summary>
<p>本页全部组合来自一块自制双层板的离散端点枚举。比例以当前电源电压计，灌流单位 mA。上行与下行门限必须在同一物理样本中相减。输出指令、逻辑电平与灌流分别检查。只在网页上改值不会启动原生引擎。</p>
<p>正式记录独立检查两批决策。每单须使用同一物料满足所有负载。七份可行工单与两份冲突工单分开统计。单套固定配方最多通过 <span id="best"></span> 份可行工单。未调用模型或验证实物。</p>
<p>用导出的 JSON 创建新工程，再用返回的 receipt 完成原生验收。下面的 $ENGINE 指已经准备好的隔离镜像。</p><pre id="cmd"></pre>
</details>
</main><script type="application/json" id="data">__JSON__</script><script>__SCRIPT__</script></html>"""

CSS = """
*{box-sizing:border-box}body{margin:0;background:#f1f3f6;color:#16384d;font:15px/1.55 system-ui,"PingFang SC",sans-serif}
main{max-width:1190px;padding:22px 4% 40px;margin:auto}header,.row,nav,.actions{display:flex;justify-content:space-between;align-items:center;gap:10px;flex-wrap:wrap}
header{border-bottom:1px solid #c9d4dd;padding-bottom:14px;font-size:13px;color:#51677b}header b{font-size:20px;color:#16384d}.chip{color:#b24d1e}
h1{margin:20px 0 5px;font-size:clamp(25px,3vw,36px);line-height:1.35;text-wrap:balance;letter-spacing:-1px}
h2{font-size:18px;margin:0}p,small,.small,#selection,#history,#legend{font-size:13px;color:#506780}p{margin:4px 0 17px}
button,select{background:white;color:#16384d;border:1px solid #cbd6df;padding:8px 11px;cursor:pointer;font:inherit;border-radius:7px}
button:hover:enabled,select:hover{border-color:#006f74}button:focus-visible,select:focus-visible,summary:focus-visible{outline:3px solid #ce762c;outline-offset:2px}
nav{gap:7px;display:grid;grid-template-columns:repeat(9,1fr);margin-bottom:14px}
nav button{font-size:14px;padding:8px 4px}nav button[aria-pressed=true],#download{background:#184860;color:#fff;border-color:#184860}
.board{display:grid;grid-template-columns:minmax(325px,39fr) minmax(470px,61fr);gap:16px}
section{background:white;border-radius:12px;border:1px solid #d8e0e7;padding:21px;min-width:0}
svg{display:block;margin:12px auto;max-width:350px;border-radius:9px;background:radial-gradient(#dce5e8 0.85px,transparent 1px) 0 0/13px 13px,#f6f9fa;width:100%;font:600 11px ui-monospace,monospace}
.parts{display:grid;grid-template-columns:1fr 1fr;gap:10px;margin-bottom:13px}label{font-size:13px;color:#465e71}select{display:block;width:100%;font-weight:550;padding:7px 8px;margin-top:3px}
.actions button{flex:auto;padding:8px 6px;font-size:13px}#selection{margin-top:9px}
strong,.ok,.bad,.quiet{border-radius:5px;background:#e0f3ee;color:#096758;padding:3px 7px;font-size:13px;font-weight:600}
.bad{background:#fff0e8;color:#9a3a18}.quiet{color:#546575;background:#e9edf1}
.load{padding:12px;background:#f8f9fb;border:1px solid #e3e9ee;border-radius:8px;margin:10px 0}
.load .row{font-size:14px;margin-bottom:8px}.meter{display:grid;grid-template-columns:65px 1fr 117px;gap:10px;align-items:center;font-size:13px;line-height:1.85}
.rail{height:9px;position:relative;background:#e3e8ee;border-radius:4px}.rail i,.rail em{position:absolute;display:block;height:100%;background:#b0d8cc;border-radius:4px}
.rail em{background:#116978;height:5px;top:2px;min-width:4px}.out em{background:#c15025}.out{color:#a53b15;font-weight:600}
tt{font:12px ui-monospace,monospace;text-align:right}#legend{font-size:12px}#legend i,#legend em{display:inline-block;width:17px;background:#b0d8cc;height:8px}#legend em{background:#116978;height:5px}#legend span{color:#c15025}#hint{margin-top:11px;font-size:14px}
.history{margin:16px 0}#plans{display:grid;grid-template-columns:repeat(4,1fr);gap:9px;margin:14px 0}
#plans button{text-align:left;font-size:14px}#plans [aria-pressed=true]{background:#f3f9f9;border-color:#216f73;box-shadow:inset 0 -3px #216f73}
button:disabled{cursor:default;background:#f6f7f8}#plans small{display:block;font:13px/1.8 ui-monospace,monospace;margin-top:8px}
summary{cursor:pointer;font-size:14px}details p{max-width:78ch;margin-top:10px}pre{font-size:13px;overflow:auto;background:#e7ecf0;padding:12px;border-radius:6px}
@media(max-width:920px){.board{display:block}.board section+section{margin-top:12px}.parts{grid-template-columns:repeat(4,1fr)}#plans{grid-template-columns:1fr 1fr}}
@media(max-width:600px){main{padding:12px 4% 25px}.parts{grid-template-columns:1fr 1fr}section{padding:14px}nav{gap:4px;grid-template-columns:repeat(5,1fr)}header b{font-size:17px}header{font-size:12px}.meter{grid-template-columns:59px 1fr 103px;gap:6px;font-size:12px}tt{font-size:11px}.load{padding:9px}.load .row{font-size:13px;gap:5px}#plans button{padding:9px;font-size:13px}#plans small{font-size:11px}.row{gap:6px}}
@media(max-width:360px){#plans{grid-template-columns:1fr}.meter{grid-template-columns:53px 1fr 98px}.actions button{min-width:100%}}
"""

JS = r"""
const q=id=>document.getElementById(id), D=JSON.parse(q('data').textContent);
let active='C5', parts=[110,120,330,18];
const names=['高电平','低电平','上行门限','下行门限','滞回宽度','灌流','共模范围','方向保持'];
const modes={replace:'直接换料',pull:'仅加上拉',nominal:'标称搜索',joint:'容差搜索'};
const initial=[100,100,330,0],spec=()=>D.orders[active],idx=()=>parts.reduce((n,v,i)=>n*D.axes[i].length+D.axes[i].indexOf(v),0);
const stamp=(ok,text)=>'<span class="'+(ok?'ok':'bad')+'">'+text+'</span>';
const same=a=>a&&a.every((x,i)=>x===parts[i]);
function select(values){parts=[...values];draw()}
function openOrder(k){active=k;const p=spec().plans;select(p.joint.parts||p.nominal.parts||initial)}
for(const key of Object.keys(D.orders)){
 const b=document.createElement('button');b.textContent=key;b.onclick=()=>openOrder(key);q('jobs').append(b)
}
D.axes.forEach((axis,i)=>{
 const l=document.createElement('label');l.textContent=['R1 分压上臂','R2 分压下臂','R3 正反馈','R4 输出上拉'][i];
 const field=document.createElement('select');field.id='part'+i;
 for(const v of axis)field.add(new Option(v||'不装',v));
 field.onchange=()=>{parts[i]=Number(field.value);draw()};l.append(field);q('parts').append(l)
});
function meter(k,failed,r,lo,hi,limit){
 const point=v=>Math.max(0,Math.min(100,100*v/limit)),x=point(r[0]),y=point(r[r.length-1]);
 const label=r.map(v=>(k===5?v:v*100).toFixed(k===5?4:2)).join('–')+(k===5?' mA':'%');
 const target=k===5?'≤ '+hi+' mA':(lo*100).toFixed(0)+'–'+(hi*100).toFixed(0)+'%';
 return '<div class="meter '+(failed?'out':'')+'" title="要求 '+target+'"><span>'+names[k]+'</span><div class="rail"><i style="left:'+point(lo)+'%;width:'+(point(hi)-point(lo))+'%"></i><em style="left:'+Math.min(98,x)+'%;width:'+(y-x)+'%"></em></div><tt>'+label+'</tt></div>'
}
function load(tag,at){
 const [k,cap]=D.fixtures[tag],x=D.arrays[k][at],bad=D.flags[tag][at];
 const metrics=[[[x[0]],.7,1,1],[[x[1]],0,.30,1],[x.slice(2,4),.54,.59,1],[x.slice(4,6),.41,.46,1],[x.slice(6,8),.1,.15,.3],[[x[8]],0,cap,Math.max(cap*1.8,x[8]*1.15)]];
 let h='<div class="load"><div class="row"><b>'+k+' kΩ · 上限 '+cap.toFixed(2)+' mA</b>'+stamp(!bad,bad?'越界':'符合')+'</div>';
 h+=metrics.map((r,i)=>meter(i,bad&(1<<i),...r)).join('');
 if(bad)h+='<small>未满足　'+names.filter((_,i)=>bad&(1<<i)).join('、')+'</small>';
 return h+'</div>'
}
function draw(){
 const job=spec(),at=idx(),ok=job.loads.every(tag=>!D.flags[tag][at]);
 for(const b of q('jobs').children)b.setAttribute('aria-pressed',b.textContent===active);
 parts.forEach((v,i)=>{q('part'+i).value=v;q('r'+(i+1)).textContent=(i===1?'':'R'+(i+1)+' ')+(v?v+'k':'DNP')});
 q('link').style.opacity=parts[3]?1:0.2;q('link').setAttribute('stroke-dasharray',parts[3]?'none':'4 4');
 q('title').textContent=active+' · 电阻配置';q('result').className=ok?'ok':'bad';q('result').textContent='试算'+(ok?'符合':'未通过');
 q('count').textContent='3,000 种组合中有 '+job.total+' 种满足本单全部约束。电压以供电百分比显示。';
 q('loads').innerHTML=job.loads.map(tag=>load(tag,at)).join('');
 q('hint').textContent=job.total===0?(active==='C7'?'两边分别有 18 和 36 个解，但可用的上拉档位没有交集。':'现有器件范围内没有合格组合，应复核电流上限。'):
 !parts[3]?'开漏输出释放后，反馈网络仍会传递电压。此时需要核对能否达到供电的 70%。':
 ok?(job.total===1?'这是目录中唯一满足两个负载的配方。':'全部离散端点符合要求。可与其他配方比较改动数量。'):'核对高电平与灌流之间的取舍。更强的上拉也会改变正反馈和触发点。';
 q('selection').textContent='相对初稿变更 '+parts.filter((v,i)=>v!==initial[i]).length+' 个电阻位置，另更换 U1。';
 const cards=[],refs=[];
 for(const [m,p] of Object.entries(job.plans)){
   const b=document.createElement('button'),hit=!!same(p.parts);b.disabled=!p.parts;b.setAttribute('aria-pressed',hit);
   b.innerHTML='<div class="row"><b>'+modes[m]+'</b>'+(p.parts?stamp(p.status==='pass',p.status==='pass'?'通过':'失败'):'<span class="quiet">转人工</span>')+'</div><small>'+(p.parts?p.parts.join(' / '):'未交付')+'</small>';
   b.querySelector('small').innerHTML+='<br>通过 '+D.totals.arms[m].passed+' / 7 份可行单';b.title='搜索量 '+p.units.toLocaleString('en-US');if(hit)refs.push(p.ref);
   b.onclick=()=>{select(p.parts);q('plans').children[cards.indexOf(b)].focus({preventScroll:true})};cards.push(b)
 }
 q('plans').replaceChildren(...cards);
 q('history').textContent=refs.length?'本单存档中有同一配方，工程指纹前 16 位为 '+refs[0].slice(0,16)+'。':'本单四种策略均未交付当前配方。上方只显示试算。';
 q('best').textContent=D.best;
 q('cmd').textContent='copperloop comparator build '+active+' --selection '+active+'.json --out new-board\n'+'copperloop comparator verify new-board --receipt "$RECEIPT" --image "$ENGINE" --out check-board';
}
q('reset').onclick=()=>select(initial);
q('download').onclick=()=>{
 const record={order:active,design:['TLV7041DBVR',...parts]};
 const url=URL.createObjectURL(new Blob([JSON.stringify(record,null,2)],{type:'application/json'}));
 const a=document.createElement('a');a.href=url;a.download=active+'.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),2000)
};
openOrder(active)
"""
