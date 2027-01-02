"""Compact offline comparison of the sealed paired submissions."""

import json

from . import archive, contract, study

HTML = """<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>采样窗口与双版修订 · CopperLoop</title><style>
*{box-sizing:border-box}body{margin:0;color:#17373a;background:#f5f5ee;font:15px/1.65 system-ui,'PingFang SC',sans-serif}
main{max-width:1220px;margin:auto;padding:28px 4.2%}header,.line,.selector,.clock,.tag{display:flex;align-items:center;justify-content:space-between;gap:10px}
header{border-bottom:1px solid #cbd3ca;padding-bottom:18px}header b{font-size:20px;letter-spacing:-.6px}header b:before{content:'◫';color:#af4c24;margin-right:10px}
em,small,.note{font-style:normal;font-size:13px;color:#516465}em{letter-spacing:1px;text-transform:uppercase}
h1{text-wrap:balance;font-size:clamp(28px,3.6vw,42px);letter-spacing:-1px;line-height:1.25;margin:28px 0 10px}
h2{font-size:18px;margin:0}p{margin:8px 0 14px}button{font:inherit;font-size:14px;color:inherit;background:transparent;border:1px solid #cfd9d0;border-radius:7px;cursor:pointer;padding:7px 13px;line-height:1.6}
button:hover{border-color:#295c53}button[aria-pressed=true]{background:#173d3c;color:white;border-color:#173d3c}
button:focus-visible{outline:3px solid #cf6d21;outline-offset:2px}
.metrics{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:22px 0 26px}
.metric{padding:13px 17px;background:#e6ebe3;border-radius:9px}
.metric:last-child{background:#19554e;color:white}.metric:last-child small{color:#d3e6db}
strong{font-size:29px;letter-spacing:-1px;font-weight:550;line-height:1.45}
i{font:inherit;font-size:14px;opacity:.82}
.grid{display:grid;grid-template-columns:minmax(280px,35fr) minmax(410px,65fr);gap:15px;align-items:start}
aside,article{background:#fffefa;border:1px solid #d7dcd3;border-radius:14px;padding:21px;min-width:0}
#cases{display:grid;gap:8px;margin-top:15px}#cases button{display:grid;grid-template-columns:34px 1fr auto;gap:8px;align-items:center;text-align:left;padding:13px 11px}
#cases b,.num,code{font-family:ui-monospace,monospace;font-variant-numeric:tabular-nums}
#cases b{font-size:17px}#cases span{font-size:13px}#cases i{font-size:12px}
#cases button[aria-pressed=true]{box-shadow:inset 4px 0 #e2a659}
#filter{display:flex;flex-wrap:wrap;gap:6px;margin:14px 0}.selector{margin-bottom:14px;flex-wrap:wrap}
#ver{display:flex;gap:5px}#ver button{padding:4px 12px}
.pane{padding:15px;background:#f5f6f1;border-radius:9px;margin:9px 0}
.pane:last-child{background:#edf4ee}.pane h3{font-size:15px;margin:0}.pass,.fail,.neutral{font-size:13px;border-radius:6px;padding:2px 8px}
.pass{color:#00503c;background:#d2ebdf}.fail{color:#913e19;background:#fde3d2}.neutral{color:#505151;background:#e9e7db}
.clock{gap:0;align-items:stretch;background:repeating-linear-gradient(135deg,#e0e6dc 0 2px,transparent 2px 6px);border-radius:5px;overflow:hidden;margin:10px 0 6px}
.clock span{min-width:0;white-space:nowrap;overflow:hidden;text-align:center;padding:5px 0;font:12px/1.5 ui-monospace,monospace}
.wait{background:#d7e1dc}.gap{background:#e6d4b0}.read{background:#34746d;color:white}.discard{background:#8ca6a3;color:#12292c}
dl{display:grid;grid-template-columns:1fr auto;gap:5px;margin:9px 0;font-size:13px}
dd{margin:0;font-family:ui-monospace,monospace}dt{color:#536966}
hr{border:0;border-bottom:1px solid #d4dcd4;margin:18px 0}
summary{cursor:pointer;font-size:13px;color:#214e47}details{margin-top:8px}
code{overflow-wrap:anywhere;font-size:12px}footer{padding:18px 0}table{width:100%;font-size:13px;border-collapse:collapse}td,th{padding:6px 0;border-bottom:1px solid #e2e4da;text-align:right}td:first-child,th:first-child{text-align:left}
@media(max-width:830px){.grid{display:block}article{margin-top:12px}#cases{grid-template-columns:repeat(2,1fr)}#cases button{grid-template-columns:28px 1fr;gap:2px;padding:9px}#cases i{grid-column:2}.metrics{gap:7px}.metric{padding:10px}.line{flex-wrap:wrap}.tag{gap:5px}header em{font-size:11px}main{padding:16px 4%}}
@media(max-width:630px){.metrics{grid-template-columns:repeat(2,1fr);margin:16px 0}.metric small{font-size:12px}#filter{display:grid;grid-template-columns:1fr 1fr}#filter button{padding:6px 8px}aside,article{padding:14px}.pane{padding:12px}h2{font-size:17px}header b{font-size:17px}h1{margin-top:22px}}
@media(max-width:365px){#cases{grid-template-columns:1fr}.tag{flex-wrap:wrap}#cases i{grid-column:auto}}
</style>
<main><header><b>CopperLoop</b><em>ADC / 1.7.3</em></header>
<h1>同一块板，为什么要换采样时序？</h1>
<p>四份需修订的初稿，分别用四种策略处理。两种装配的电路和程序都通过，才算修订成功。</p>
<section id="metrics" class="metrics"></section>
<div class="grid"><aside><h2>工单与可行解</h2>
<div class="note">选一份初稿，查看不同修改权限的影响。</div><div id="cases"></div>
<hr><h2 id="label"></h2><div id="scope"></div>
<p class="note">此处按实际改动互斥分组。搜索策略可以选择原样保留。S2 与 S3 共用同一夹具。</p>
</aside><article>
<div class="selector"><h2 id="order"></h2><div id="ver"></div></div>
<div id="filter"></div>
<div class="line note"><span>采样时序 · µs</span><span>等待 / 试读 / 间隔 / 保留</span></div>
<div id="pair" aria-live="polite"></div>
<div id="reason" class="note"></div>
</article></div>
<footer class="note">一块合成载板，五种夹具。S0 保留、S4 范围内无解，两项单列。图中读数为 ngspice 44.2 在误差极值工况下的窗口末值，误差上限为供电的 0.2%。离线复核两轮记录，未在浏览器重新运行引擎。无模型调用或实物验证。</footer>
</main><script id="data" type="application/json">__DATA__</script><script>__SCRIPT__</script></html>"""

JS = r"""
const D=JSON.parse(document.querySelector('#data').textContent),q=id=>document.getElementById(id);
const names={keep:"保留原稿",clock:"只调时序",board:"只改硬件",joint:"联合搜索"};
const desc={S0:"保留对照",S1:"时序可修",S2:"硬件可修",S3:"需联合改",S4:"转人工",X:"短时限"};
const states={pass:'通过',acquisition_failure:'采样失败',review:'转人工',deadline:'超过时限'};
let order='S3',arm='joint',ver='B';
const pc=v=>(100*v).toFixed(4)+'%', num=v=>v.toLocaleString('en-US');
function tabs(id,items,current,html,select){
 q(id).replaceChildren(...items.map(k=>{let b=document.createElement('button');b.innerHTML=html(k);b.setAttribute('aria-pressed',k===current);
 b.onclick=()=>{select(k);draw();q(id).querySelector('[aria-pressed=true]').focus({preventScroll:true})};return b}))
}
q('metrics').innerHTML=Object.keys(names).map(k=>{
 const m=D.totals.arms[k];return '<div class="metric"><div class="line"><b>'+names[k]+'</b><strong>'+m.passed+'<i> / 4</i></strong></div><small>搜索量 '+num(m.units)+'</small></div>'
}).join('');
function card(mode,label){
 const row=D.rows[order+'/'+mode],s=row.status,config=D.orders[order];
 const badge='<span class="'+(s==='pass'?'pass':s==='review'?'neutral':'fail')+'">'+states[s]+'</span>';
 let h='<section class="pane"><div class="line"><h3>'+label+'</h3>'+badge+'</div>';
 if(s==='review')return h+'<p>在本次允许的修改范围内，未找到预计能同时通过两种装配的方案。</p><small>检查了 '+row.options+' 组组合，未提交终稿。</small></section>';
 const [a,b,n]=row.timing, m=row.native[ver],site=row.sites[ver==='A'?0:1];
 function bar(t,c){return '<span class="'+c+'" style="width:'+100*t/config[1]+'%">'+t+'</span>'}
 h+='<div class="clock">'+bar(a,'wait')+(n===2?bar(b,'discard')+bar(8,'gap'):'')+bar(b,'read')+'</div>';
 h+='<div class="line note"><span>第 '+n+' 次读数生效</span><span class="num">'+row.duration_us+' / '+config[1]+' µs</span></div>';
 h+='<dl><dt>隔离电阻网络 · kΩ</dt><dd>'+row.design.slice(1,4).join(' / ')+'</dd><dt>'+ver+' 版安装点 · 电容</dt><dd>'+site+' · '+row.design[4]+' pF</dd><dt>'+ver+' 版最大误差</dt><dd class="'+(row.errors[ver]>.002?'fail':'pass')+'">'+pc(row.errors[ver])+'</dd></dl>';
 h+='<div class="note">两个装配的结果　A '+states[row.states.A]+'　B '+states[row.states.B]+'</div>';
 h+='<details><summary>查看 '+ver+' 版模拟读数与固件</summary><p class="note">'+m.id+' · '+m.before+' → '+m.after+' · 预充 '+m.pre+' VDD</p><table><tr><th>窗口</th><th>P / VDD</th><th>H / VDD</th></tr>';
 h+=m.samples.map(([p,v],i)=>'<tr><td>'+(i+1)+'</td><td>'+p.toFixed(8)+'</td><td>'+v.toFixed(8)+'</td></tr>').join('')+'</table>';
 return h+'<p class="note">程序通过全部 1,024 个输入检查。下列十六进制与两版交付一致。</p><code>'+row.hex+'</code></details></section>'
}
function draw(){
 const [pf,us]=D.orders[order];
 tabs('cases',Object.keys(desc),order,k=>'<b>'+k+'</b><span>'+D.orders[k][0]+' pF · '+D.orders[k][1]+' µs</span><i>'+desc[k]+'</i>',k=>order=k);
 tabs('filter',Object.keys(names),arm,k=>names[k],k=>arm=k);
 tabs('ver',['A','B'],ver,k=>k+' 版',k=>ver=k);
 q('order').textContent=order+'　'+pf+' pF · 限时 '+us+' µs';
 q('label').textContent=order+' 的离散枚举';
 const lab={keep:'原样',firmware:'只调时序',hardware:'只改硬件',both:'两者均改'};
 q('scope').innerHTML='<table><tr><th>实际改动</th><th>通过</th><th>检查</th></tr>'+Object.keys(lab).map(k=>{const g=D.groups[order][k];return '<tr><td>'+lab[k]+'</td><td>'+g.passed+'</td><td>'+g.tested+'</td></tr>'}).join('')+'</table>';
 q('pair').innerHTML=card('keep','初稿')+(arm==='keep'?'':card(arm,names[arm]));
 const r=D.rows[order+'/'+arm];q('reason').textContent='本次搜索量 '+num(r.units)+' / 1,000,000。'+(r.status==='pass'?'更换 '+r.parts_changed+' 个元件，移动 '+r.sites_moved+' 个安装点，'+(r.changed_clock?'调整了时序。':'保留原时序。'):'所选装配的结果不能代表另一版。');
}
draw();
"""


def save(folder, out):
    report, raw, choices = archive.verified(folder)
    if not report["totals"]["calibrated"]:
        raise ValueError("unconfirmed_inputs")
    groups = choices["contrasts"]
    for key in study.roster():
        row = report["rows"][key]
        if row["status"] == "review":
            continue
        if row["status"] not in ("pass", "acquisition_failure") or row["design"][0] != "isolated":
            raise ValueError("expected_archive")
        row["hex"] = raw["decisions"][key]["submission"]["firmware"]
        row["native"] = {}
        for ver, entry in raw["assignments"][key].items():
            g = raw["grades"][entry]
            w = g["measurement"]["witnesses"]["error"]
            row["native"][ver] = dict(
                id=w["corner"]["id"],
                before=w["before"],
                after=w["after"],
                pre=w["pre"],
                samples=g["simulation"]["measurements"][0]["samples"],
            )
    payload = json.dumps(
        dict(**report, orders=contract.ORDERS, groups=groups),
        sort_keys=True,
        separators=(",", ":"),
        ensure_ascii=True,
        allow_nan=False,
    )
    with out.open("x", encoding="utf-8") as stream:
        stream.write(
            HTML.replace("__SCRIPT__", JS).replace("__DATA__", payload.replace("<", "\\u003c"))
        )
    return report["totals"]
