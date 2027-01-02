"""Offline Chinese inspector for the reviewed synthetic carrier runs."""

import json

from . import limits, study, visual

CSS = """
*{box-sizing:border-box}
:root{--ink:#132f34;--muted:#50686c;--brand:#007362;--line:#d8e2df;--low:#a04425;--light:#eff5f2}
body{margin:0;background:#f3f5f1;color:var(--ink);font:15px/1.58 system-ui,"PingFang SC","Microsoft YaHei",sans-serif}
main,header{max-width:1210px;margin:auto;padding:0 28px}
header,.row,.tabs,.key{display:flex;align-items:center;justify-content:space-between;gap:10px;flex-wrap:wrap}
header{padding-block:21px;border-bottom:1px solid var(--line)}
.brand{display:inline-flex;align-items:center;gap:10px;font-size:19px;letter-spacing:-.5px}
.mark{display:inline-block;border:6px double currentColor;border-radius:50%;height:22px;width:22px;color:var(--brand)}
h1,h2,p,figure{margin:0}
h1{font-size:clamp(27px,3.2vw,40px);line-height:1.3;letter-spacing:-1px;margin-block:8px 10px}
h2{font-size:18px;letter-spacing:-.3px;line-height:1.5}
small,.note,footer{font-size:13px;color:var(--muted)}
.hero{padding:27px 0 19px}
.kicker{font:600 12px ui-monospace,monospace;color:var(--brand);letter-spacing:1.2px}
.hero p{color:#415f61}
.grid{display:grid;grid-template-columns:minmax(0,1.15fr) minmax(0,1fr);gap:15px}
section{background:white;min-width:0;border:1px solid var(--line);border-radius:16px;padding:21px;margin-bottom:14px}
.grid section{display:flex;flex-direction:column}
.grid figure{margin-block:auto}
#orders,.tabs,.chips{display:flex;gap:6px;flex-wrap:wrap;align-items:center;justify-content:flex-start}
button{border:1px solid var(--line);background:#fff;color:var(--ink);border-radius:9px;font:inherit;font-weight:550;padding:7px 15px;cursor:pointer}
button:hover{border-color:var(--brand);background:var(--light)}
button:focus-visible{outline:3px solid #a96713;outline-offset:2px}
button[aria-pressed=true]{background:#153e41;color:white;border-color:#153e41}
#orders{margin-bottom:18px}
#orders button{font-size:15px;padding:8px 20px;border-radius:24px}
#arms{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:15px 0}
#arms button{text-align:left;font-weight:450;font-size:13px;padding:12px 14px;line-height:1.8}
#arms button[aria-pressed=true]{border-color:#067b68;box-shadow:inset 0 0 0 1px #067b68;background:#ebf7f1;color:var(--ink)}
#arms b{display:block;font-size:16px}
#arms strong{font-size:18px;font-variant-numeric:tabular-nums}
.good{color:var(--brand)}.bad{color:var(--low)}.neutral{color:var(--muted)}
#arms span{margin-left:6px}
#caption{background:var(--light);border-radius:10px;padding:11px 15px;font-size:14px}
.tabs button,.chips button{padding:4px 10px;font-size:13px}
figure svg{display:block;height:auto;margin:12px 0 5px}
svg text{font-variant-numeric:tabular-nums}
#receipt{overflow-wrap:anywhere}
.eyebrow{display:block;font-size:13px;color:var(--muted);margin-bottom:6px}
table{width:100%;border-collapse:collapse;font-size:14px;text-align:right;font-variant-numeric:tabular-nums}
td,th{padding:7px 3px;border-bottom:1px solid #e9efeb}
th{font-size:12px;color:var(--muted);font-weight:500}
th:first-child,td:first-child{text-align:left}
tr:last-child td{border:0}
.warning{background:#fff5e9;color:#943613}
#sweep{display:grid;grid-template-columns:1fr 1fr;align-items:center;gap:30px}
#map{display:grid;grid-template-columns:repeat(11,1fr);gap:3px;margin:18px auto;width:min(100%,420px)}
#map button,#map span{min-width:0;text-align:center;border:0;line-height:1.2;font-size:13px;padding:0;border-radius:4px;aspect-ratio:1.24;display:grid;place-items:center}
#map button{background:#edf1ee;color:#6c8080}
#map button[data-n="1"]{background:#b8e6d4;color:#08483c}
#map button[data-n="2"]{background:#30826f;color:white}
#map button[data-n="3"]{background:#124943;color:white}
#map button[aria-pressed=true]{outline:2px solid #cf6c24;outline-offset:0}
.focus{color:var(--brand);font-size:clamp(25px,3vw,36px);font-variant-numeric:tabular-nums;margin:6px 0}
#space p,#checks p{margin:11px 0;color:var(--muted)}
#checks{display:grid;grid-template-columns:repeat(3,1fr);gap:7px 18px;font-size:14px;margin-top:12px}
#checks div{display:flex;justify-content:space-between;gap:4px;border-bottom:1px solid #eaf0ed;padding:5px 0}
details summary{cursor:pointer;font-weight:650}footer{padding:2px 0 40px}
[hidden]{display:none!important}
@media(max-width:850px){.grid,#sweep{grid-template-columns:1fr;gap:0}#arms,#checks{grid-template-columns:repeat(2,1fr)}
main,header{padding-inline:15px}section{padding:15px}.hero{padding:20px 0 16px}}
@media(max-width:520px){#orders button{padding:6px 11px;font-size:14px}#arms{gap:6px}
#arms button{padding:9px;font-size:12px}#arms strong{font-size:16px}#arms b{font-size:14px}
#arms span{display:block;margin:0}.grid figure{margin-inline:-9px}#checks{grid-template-columns:1fr}
table{font-size:12px}th,td{padding:7px 1px}.hero p{font-size:14px}header{padding-block:14px}}
"""
HTML = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline';script-src 'unsafe-inline'">
<title>CopperLoop · 两路信号，一个读口</title>
<style>__CSS__</style>
<header><b class="brand"><i class="mark"></i>CopperLoop</b><small>设计复核　/　v1.7.0</small></header>
<main>
<div class="hero"><div class="kicker">01　/　共享 ADC　·　开发实验</div>
<h1>两路信号，一个模拟读口</h1>
<p>让一个测试点读出四种状态。当 B 版夹具多出 40 pF，两版还能用同一套物料和解码阈值吗？</p></div>
<nav id="orders" aria-label="工单"></nav>
<section><div class="row"><h2 id="title"></h2><small>同一合成板 · 每种策略仅一次提交</small></div>
<div id="arms" aria-label="选择策略"></div><div id="caption" aria-live="polite"></div></section>
<div class="grid" id="design">
<section><div class="row"><h2>交付图纸</h2><div id="view" class="tabs"></div></div>
<figure></figure><div id="receipt" class="note"></div></section>
<section><div class="row"><h2>独立验收</h2><div id="assembly" class="chips"></div></div>
<div id="readout"></div></section></div>
<section id="sweep"><div>
<h2>100 对位置中，哪些能共用同一电路？</h2><div id="map" aria-label="行代表 A 版，列代表 B 版"></div>
<div class="note">行是 A 版，列是 B 版。每格为可行配方数，横线表示零。点选可查看余量。</div>
</div><div id="space" aria-live="polite"></div></section>
<section><details><summary id="summary"></summary><div id="checks"></div></details></section>
<footer>离线档案复核 · 1 块自建开发板，4 道可行工单和 1 道冲突对照。两次独立执行用于复现，未调用模型。工位负载为题设，走线为固定模板。全部结果仅限线性单极点假设，未做实板、采样开关或电磁验证。</footer>
</main><script>const data=__DATA__;</script><script>__JS__</script></html>"""

JS = """
const q=x=>document.querySelector(x)
const orders={shared:'双版共用',balanced:'常规采集',headroom:'上端留量',fault:'限流保护',conflict:'冲突对照'}
const desc={shared:'两种夹具共用元件与阈值',balanced:'单版读取四种输入状态',headroom:'满量程输出不得高于 0.95',fault:'限制故障电流至 40 µA',conflict:'满量程至少 0.90，故障电流至多 26 µA'}
const arms={carry:'沿用旧方案',fixed:'按零负载选型',middle:'按中位负载选型',joint:'联合规划'}
const labels={span:'满量程下限',headroom:'上端留量',gap:'最小净间隔',fault:'钳位电流 µA',legacy:'旧端口扰动',glitch:'脉冲偏移',settle:'采样残差'}
const verdict={pass:'通过',electrical_failure:'电气失败',decoder_failure:'阈值失败',abstained:'拒答'}
const fmt=v=>(100*v).toFixed(3)+'%'
const btn=(k,t,on)=>'<button type="button" data-key="'+k+'" aria-pressed="'+on+'">'+t+'</button>'
let order='shared',mode='joint',view='board',assembly='B',pair='8/1'
function group(id,items,choice,apply){
 let el=q(id)
 if(el.childElementCount!==Object.keys(items).length)el.innerHTML=Object.keys(items).map(k=>btn(k,'',k===choice)).join('')
 for(let b of el.children){
  let k=b.dataset.key
  b.setAttribute('aria-pressed',k===choice)
  b.innerHTML=items[k]
  b.onclick=()=>{apply(k);draw()}
 }
}
function show(r){
 const ids=Object.keys(r.assemblies)
 if(!ids.includes(assembly))assembly=ids[0]
 group('#assembly',Object.fromEntries(ids.map(k=>[k,k+' 版'])),assembly,k=>assembly=k)
 group('#view',{board:'板图',circuit:'原理图',bands:'电平'},view,k=>view=k)
 let item=r.assemblies[assembly],doc=data.views[item.key]
 q('figure').innerHTML=doc[view]
 q('#receipt').innerText='已交阈值 '+r.thresholds.map(t=>t.toFixed(5)).join(' / ')+'　·　该版新增走线 '+item.track_mm.toFixed(3)+' mm。'+(view==='board'?'按提交文件绘制，省略地铜。':view==='bands'?'图上标记为本工况的区间中点。':'图中电源驱动与测试夹具从略。')
 let tr=''
 for(const [i,[k,label]] of Object.entries(labels).entries()){
  let v=doc.values[k],t=doc.limits[i],slack=(v/t-1)*(i<3?1:-1),n=k==='fault'?2:6
  tr+='<tr class="'+(slack<0?'warning':'')+'"><td>'+label+'</td><td>'+v.toFixed(n)+'</td><td>'+(i<3?'≥ ':'≤ ')+Number(t.toFixed(6))+'</td><td>'+fmt(slack)+'</td></tr>'
 }
 q('#readout').innerHTML='<p style="margin:12px 0"><b class="'+(item.status==='pass'?'good':'bad')+'">'+verdict[item.status]+'</b>　工位 '+item.site+' · 附加 '+item.extra_pf+' pF</p><table><thead><tr><th>验收项</th><th>保守界</th><th>要求</th><th>相对余量</th></tr></thead><tbody>'+tr+'</tbody></table><div class="note" style="margin-top:12px">固定阈值最小剩余间隔 '+Math.min(...item.decoder).toFixed(6)+'。除电流外均按电源电压归一。<br>KiCad 检查通过 · '+item.corners.toLocaleString('en-US')+' 个角点 · '+item.ngspice+' 组 ngspice 极值复核</div>'
}
function draw(){
 group('#orders',orders,order,k=>{order=k;assembly=k==='shared'?'B':'A'})
 q('#title').innerText=desc[order]
 let options={}
 for(let [k,title] of Object.entries(arms)){
  let r=data.rows[order+'/'+k]
  let value=r.margin===undefined?'未提交':fmt(r.margin)
  let badge='<strong>'+value+'</strong><span class="'+(r.status==='pass'?'good':r.status==='abstained'?'neutral':'bad')+'">'+verdict[r.status]+'</span>'
  options[k]='<b>'+title+'</b>'+badge+'<br>工作量 '+r.work.toLocaleString('en-US')
 }
 group('#arms',options,mode,k=>mode=k)
 let r=data.rows[order+'/'+mode]
 q('#design').hidden=!r.assemblies
 let info='百分比为七项电气约束中最小的相对余量，双版取较差值。'
 if(r.assemblies){
  let [t,a,b,x,c]=r.design
  info=(t==='isolated'?'串联隔离':'对地分流')+'　·　R3 / R4 / R5 为 '+[a,b,x].join(' / ')+' kΩ，C1 为 '+c+' pF。'+info
  show(r)
 }else info='搜索未找到候选。该题可由约束独立判定无解，源阻至少为 133.27 kΩ，接入 1 MΩ 后输出上限约为 0.882，低于 0.90。拒答单列，不计作交付。'
 q('#caption').innerText=info
 q('#sweep').hidden=order!=='shared'
}
function inspect(){
 let [a,b]=pair.split('/').map(Number)
 let cell=data.cells.find(c=>c.positions.A===a&&c.positions.B===b)
 for(let el of q('#map').querySelectorAll('button'))el.setAttribute('aria-pressed',el.dataset.key===pair)
 q('#space').innerHTML='<div class="kicker">02　/　离线穷举校准</div><div class="focus"><b>A'+a+' · B'+b+'</b>　'+cell.certified+' 种</div><h2>'+(cell.certified?'最佳最小余量 '+fmt(cell.best_min_slack):'没有可共用的合格组合')+'</h2><p>夹具附加负载分别为 '+a+' pF 和 '+(40+b)+' pF，位置成本为 '+(a+b)+'。每对位置检查 243,890 种有序配方。</p><p>共 19 对位置可用，28 个组合来自 3 种配方。联合规划与中位选型均通过。前者选择 A8、B1，较后者少用 2 点位置成本，余量增加约 0.231 个百分点。</p><div class="note">本图展示独立电气筛查。图中每格没有逐一运行 KiCad。点选位置只影响本区域。</div>'
}
let map='<span>A/B</span>'
for(let n=1;n<=10;n++)map+='<span>'+n+'</span>'
for(let cell of data.cells){
 let {A:a,B:b}=cell.positions
 if(b===1)map+='<span>'+a+'</span>'
 map+='<button data-n="'+cell.certified+'" aria-label="A'+a+' B'+b+'，合格配方 '+cell.certified+'" data-key="'+a+'/'+b+'">'+(cell.certified||'–')+'</button>'
}
q('#map').innerHTML=map
for(let el of q('#map').querySelectorAll('button'))el.onclick=()=>{pair=el.dataset.key;inspect()}
q('#summary').innerText='校准记录　·　12 / 12 符合预期'
q('#checks').innerHTML=Object.entries(data.controls).map(([k,v])=>'<div>'+k+'<b class="good">'+v+'</b></div>').join('')
draw();inspect()
"""

CONTROLS = {
    "shunt_near": ("分流 · 近端", "通过"),
    "shunt_far": ("分流 · 远端", "通过"),
    "isolated_near": ("隔离 · 近端", "通过"),
    "isolated_far": ("隔离 · 远端", "通过"),
    "unmodified": ("未修改", "缺少电路"),
    "broken": ("拆除一段走线", "断连"),
    "old_value": ("旧下拉阻值变化", "保护失败"),
    "missing_order": ("漏装元件", "BOM 失败"),
    "identical_weights": ("两输入等权", "间隔不足"),
    "pulse": ("A5", "脉冲超限"),
    "settling": ("B3", "残差超限"),
    "bad_threshold": ("错误阈值", "解码失败"),
}


def payload(report, data, reference):
    rows = report["rows"]
    if not report["totals"]["calibrated"] or report["controls"] != {k: True for k in CONTROLS}:
        raise ValueError("uncalibrated")
    views = {}
    for name, row in rows.items():
        profile = limits.fixture(study.profile(name.split("/")[0]))
        for item in row.get("assemblies", {}).values():
            key = item["key"]
            if key in views:
                continue
            m = data["grades"][key]["measurement"]
            views[key] = dict(
                values=m["bounds"]["metrics"],
                limits=[
                    profile.min_high,
                    1 - profile.max_high,
                    profile.decoded_gap,
                    profile.fault_ua,
                    profile.legacy_shift,
                    profile.max_excursion,
                    profile.residual,
                ],
                board=visual.board(row["design"], item["site"]),
                circuit=visual.circuit(row["design"]),
                bands=visual.bands(m["endpoint"]).replace("固定阈值", "区间中点"),
            )
    return dict(
        rows=rows,
        views=views,
        cells=reference["scenarios"]["shared"]["cells"],
        controls=dict(CONTROLS.values()),
    )


def render(report, data, reference):
    raw = json.dumps(
        payload(report, data, reference),
        ensure_ascii=False,
        sort_keys=True,
        allow_nan=False,
        separators=(",", ":"),
    )
    raw = raw.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return HTML.replace("__CSS__", CSS).replace("__JS__", JS).replace("__DATA__", raw)
