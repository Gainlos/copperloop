"""Offline keyboard explorer. Copper and voltage arrays come from independent read-back."""

import json

from . import matrix


def render(summary, data, items):
    boards = {}
    for name, rec in data["records"].items():
        if rec["status"] != "measured":
            continue
        board = rec["physical"]
        points = {}
        for i, tag in enumerate(("fast", "slow")):
            points[tag] = {
                "".join(map(str, p["action"])): [
                    p["bits"],
                    p["volts"],
                    round(min(p["margin_v"]), 6),
                ]
                for chunk in rec["measurements"]
                for p in chunk["runs"][i]["patterns"]
            }
        boards[name] = dict(copper=board["observation"], points=points, **summary["designs"][name])
    cases = {
        k: dict(
            board=r["board"],
            status=r["status"],
            table=items[1][k]["table"],
            collisions=r["collisions"],
        )
        for k, r in summary["outcomes"].items()
    }
    payload = dict(
        boards=boards,
        cases=cases,
        arms=summary["totals"]["arms"],
        orders={
            f"{a}{b}": ["".join(map(str, keys)) for keys in matrix.actions((a, b))]
            for a, b in matrix.pairs()
        },
    )
    blob = json.dumps(payload, ensure_ascii=True, separators=(",", ":"), allow_nan=False)
    return _HTML.replace("__DATA__", blob.replace("<", r"\u003c"))


_HTML = r"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>九键和弦 · CopperLoop</title>
<style>
*{box-sizing:border-box}body{background:#f6f5ef;color:#19352f;margin:0;font:15px/1.6 system-ui,sans-serif}
main{max-width:1150px;padding:26px 28px 50px;margin:auto}header,.line,.row{display:flex;justify-content:space-between;align-items:center;gap:12px}
header{padding-bottom:14px;border-bottom:1px solid #c6cdc1;font:600 14px monospace;letter-spacing:.08em}
header span:last-child{color:#536961;font-size:13px}h1{font-size:clamp(28px,4vw,44px);letter-spacing:-.03em;line-height:1.24;margin:24px 0 10px}
p{margin:0 0 18px;color:#486059}h2{font-size:18px;margin:0}button,select{border:1px solid #c4cfc5;background:#fff;border-radius:9px;font:inherit;cursor:pointer;color:inherit;min-width:0}
button:focus-visible,select:focus-visible{outline:3px solid #bb6938;outline-offset:2px}
#arms{display:grid;grid-template-columns:repeat(4,1fr);gap:10px;margin:18px 0}
#arms button{display:flex;align-items:center;justify-content:space-between;gap:8px;padding:14px;font-weight:650}
#arms strong{font:650 20px ui-monospace,monospace;letter-spacing:-1px}
#arms button[aria-pressed=true]{background:#124b40;border-color:#124b40;color:white}
#arms button[aria-pressed=true] strong{color:#d6f4ad}
.board{display:grid;grid-template-columns:1.22fr 1fr;gap:18px}
.board>section{min-width:0;padding:20px;background:#fff;border-radius:14px;border:1px solid #dbe0d7}
#art{position:relative;margin:18px 0 12px}#art svg{display:block;width:100%;border-radius:11px}
#art button{position:absolute;transform:translate(-50%,-50%);width:14%;aspect-ratio:1;border-radius:15%;background:#123830;color:#e0ebe2;border:1px solid #88a39a;box-shadow:0 4px 0 #092d29;font:700 clamp(12px,2vw,23px) monospace;padding:0}
#art button[aria-pressed=true]{background:#d5ef9c;color:#19352f;border-color:#ddeec0;box-shadow:0 2px 0 #899f67}
#art button:disabled{cursor:default;opacity:1}#art button:not(:disabled):hover{border-color:white;outline:2px solid #b2e9df}
#art button.chosen{background:#ffbb83;color:#452514;box-shadow:0 2px 0 #c87a4f}
.hint,footer,.legend{color:#576b63;font-size:13px}.hint{margin:0}.legend{display:flex;gap:14px;flex-wrap:wrap;margin:12px 0}.legend i{display:inline-block;width:16px;border-top:3px solid;margin:0 4px 3px 0}
#cost{font-size:14px;margin:12px 0 0}
select{font-weight:550;padding:5px 8px;max-width:100%;font-size:14px}
#stim{font:650 clamp(20px,3vw,27px) monospace;letter-spacing:-.04em;margin:18px 0 10px}
#signal{display:grid;grid-template-columns:27px repeat(3,1fr);gap:6px;margin:12px 0 14px}
#signal span{font:13px monospace;text-align:center;align-self:center;color:#46635c}
#signal b{padding:9px 2px;text-align:center;background:#f1f3ed;border-radius:6px;font:600 clamp(12px,1.4vw,16px) ui-monospace,monospace}
#signal .low{background:#d9eee8;color:#185047}
#decision{padding:14px 16px;margin:18px 0 12px;background:#edf4df;border-radius:10px}
#decision[data-kind=bad]{background:#feecdf;color:#8b401c}#decision b{font-size:17px;display:block}
#decision div{margin:5px 0 0;font-size:14px}#decision button{display:block;background:transparent;color:inherit;border-color:currentColor;margin-top:9px;padding:4px 10px;font-weight:550}
code{font:600 15px monospace;color:#1c5f4a}footer{margin-top:20px;line-height:1.8}
@media(max-width:850px){main{padding:18px 16px}.board{grid-template-columns:1fr}#arms{grid-template-columns:repeat(2,1fr)}#art button{font-size:clamp(12px,4vw,21px)}}
@media(max-width:500px){main{padding:14px 11px}.board>section{padding:13px}.row,.line{flex-wrap:wrap;gap:6px}#arms button{font-size:13px;padding:10px 8px}#arms{gap:6px}#arms strong{font-size:17px}header,header span:last-child{font-size:11px}h2{font-size:16px}}
</style>
<main><header><span>COPPERLOOP / 09</span><span>KiCad 10 · ngspice 44.2</span></header>
<h1>三个键，为什么读出四个低电平？</h1>
<p>按住两枚修饰键，切换第三键。比较四种接法，看看哪些动作在扫描时会混淆。</p>
<nav id="arms" aria-label="装配策略"></nav><div class="board">
<section><div class="row"><h2>九键面板</h2><label>修饰键 <select id="pair"></select></label></div>
<div id="art"></div><div class="legend"><span><i style="color:#ca7a39"></i>正面铜线</span><span><i style="color:#3381a1"></i>背面铜线</span><span>绿色为修饰键 · 橙色为第三键</span></div>
<div id="cost"></div></section>
<section><div class="row"><h2>逐行扫描</h2><select aria-label="电气条件" id="corner"><option value="slow">慢端 · 10.5 kΩ</option><option value="fast">快端 · 9.5 kΩ</option></select></div>
<div id="stim"></div><div class="line"><label>动作 <select id="action"></select></label><code id="scan"></code></div>
<div id="signal"></div><p class="hint">依次在 9、19、29 µs 读三列。≤ 0.99 V 为低，≥ 2.31 V 为高。表内单位为 V。</p>
<div id="decision" aria-live="polite"></div><div id="status" class="hint"></div>
</section></div>
<footer>上方分数为同一产品的 16 张开发工单，每张要求识别 53 种动作。每套硬件可更换键表。板图按保存后的铜线与过孔绘制，按键和二极管为示意。电压来自两个合成条件下的瞬态仿真，未实测硬件。页面仅读取本地记录。</footer></main>
<script>
const d=__DATA__,q=id=>document.getElementById(id),names={bare:"无二极管",fixed:"固定一版",dual:"双模板",single:"单管规则"};
let arm="bare";const label=s=>[...s].map(k=>"K"+k).join(" + ")||"空闲",opt=(s,t)=>new Option(t,s);
for(const k of Object.keys(d.orders).sort())q("pair").add(opt(k,label(k)));
for(const [k,n]of Object.entries(names)){const b=document.createElement("button");b.dataset.arm=k;b.innerHTML=n+"<strong>"+d.arms[k].passed+"/16</strong>";b.onclick=()=>{arm=k;show()};q("arms").append(b)}
function choose(s){q("action").value=s;show()}
function reset(){const p=q("pair").value,ls=d.orders[p];q("action").replaceChildren(...ls.map(s=>opt(s,label(s))));choose(p==="01"?"013":ls[46])}
function draw(b,sel,pair){
const c=b.copper;let svg='<svg viewBox="0 0 76 60" aria-hidden="true"><rect width="76" height="60" fill="#104339"/><g stroke-linecap="round">';
for(const layer of ["B.Cu","F.Cu"])for(const [l,x,y,a,z] of c.tracks)if(layer===l)svg+='<path d="M'+x+' '+y+'L'+a+' '+z+'" stroke="'+(l==="F.Cu"?"#e4a061":"#70b5de")+'" stroke-width=".33"/>';
for(const [x,y] of c.vias)svg+='<circle cx="'+x+'" cy="'+y+'" r=".45" fill="#f8d290"/>';
for(const [r,n,x,y] of c.pads){svg+='<circle cx="'+x+'" cy="'+y+'" r=".68" fill="#eaca85"/><circle cx="'+x+'" cy="'+y+'" r=".3" fill="#133d38"/>';if(r.startsWith("D")&&n==="1")svg+='<rect x="'+(x+1.7)+'" y="'+(y-.95)+'" width="3.9" height="1.9" rx=".5" fill="#fde9a3"/><path stroke="#253334" stroke-width=".45" d="M'+(x+2.4)+' '+(y-.9)+'v1.8"/>'}
svg+='</g><text x="72" y="3" text-anchor="end" fill="#bbd4c3" font-family="monospace" font-size="2.2">CHORD / 09</text></svg>';q("art").innerHTML=svg;
for(let k=0;k<9;k++){const s=String(k),btn=document.createElement("button");btn.style.left=(18+22*(k%3))*100/76+"%";btn.style.top=(18+16*Math.floor(k/3))*100/60+"%";btn.textContent="K"+k;btn.disabled=pair.includes(s);btn.setAttribute("aria-pressed",sel.includes(s));if(sel.includes(s)&&!btn.disabled)btn.className="chosen";btn.onclick=()=>choose([...pair,s].sort().join(""));q("art").append(btn)}
}
function show(){
const pair=q("pair").value,s=q("action").value,a=d.cases[pair+"-"+arm],b=d.boards[a.board], [bits,volts,margin]=b.points[q("corner").value][s];
for(const t of q("arms").children)t.setAttribute("aria-pressed",t.dataset.arm===arm);
draw(b,s,pair);
q("cost").textContent=b.cost.diodes+" 颗二极管 · "+(b.cost.length_um/1000).toFixed(2)+" mm 走线 · "+b.cost.vias+" 个过孔";
q("stim").textContent=label(s);q("scan").textContent=bits.match(/.{3}/g).join(" ");
let grid="<span></span><span>C0</span><span>C1</span><span>C2</span>";volts.forEach((v,i)=>{if(i%3===0)grid+="<span>R"+i/3+"</span>";grid+='<b class="'+(bits[i]==="0"?"low":"")+'">'+v.toFixed(3)+'</b>'});q("signal").innerHTML=grid;
const index=parseInt(bits,2),clash=a.collisions.find(v=>v.scan===index),box=q("decision"),ok=a.table[index]===Array.from(s).reduce((v,k)=>v|(1<<Number(k)),0);
box.dataset.kind=ok?"ok":"bad";box.innerHTML="<b>"+(ok?"正确识别":"无法唯一识别")+"</b><div>读到 "+(bits.split("0").length-1)+" 个低电平，最小判读余量 "+margin.toFixed(3)+" V。</div>";
if(clash){const alt=clash.keys.map(v=>v.join("")).find(z=>z!==s),btn=document.createElement("button");btn.textContent="切到同读数的 "+label(alt);btn.id="alternate";btn.onclick=()=>choose(alt);box.append(btn)}
q("status").textContent=(a.status==="pass"?"整单 53 种动作均通过":"整单有 "+a.collisions.length+" 组读数冲突")+"。该策略共使用 "+d.arms[arm].panels+" 种装配。";
}
q("action").onchange=show;q("corner").onchange=show;q("pair").onchange=reset;reset();
</script></html>"""
