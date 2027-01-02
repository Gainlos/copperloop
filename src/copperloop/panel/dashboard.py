"""Inspectable probe traces. Render only audited observations and public requirements."""

from ..ensemble import orders

ARMS = {"boolean": "只告知成败", "counterexample": "返回冲突键", "joint": "预先联合求解"}


def _keys(action):
    return " + ".join(f"K{i}" for i in action) or "空闲"


def _observation(reply):
    if reply["ok"]:
        return "理想扫描通过"
    if "bits" not in reply:
        return "扫描冲突，未提供键位"
    return f"{_keys(reply['first'])}　与　{_keys(reply['second'])}　读数相同 <code>{reply['bits']}</code>"


def _arm(arm, row):
    passed = row["status"] == "pass"
    outcome = "交付通过" if passed else "用尽预算 · 转人工" if row["budget_used"] else "转人工"
    metrics = f"预检 {row['probes']} / 12　·　本地跳过 {row['skipped']}　·　布线 {row['routes']}"
    trace = "".join(
        f'<button class="probe" aria-label="第 {i} 次预检" aria-pressed="{str(i == 1).lower()}" data-ok="{int(r["ok"])}">{i}</button>'
        for i, r in enumerate(row["replies"], 1)
    )
    notes = "".join(
        f'<div class="feedback" {"" if i == 0 else "hidden"}>{_observation(r)}</div>'
        for i, r in enumerate(row["replies"])
    )
    end = "未提交工程，未进入原生检查。"
    if passed:
        cost, signal = row["cost"], row["signal"]
        end = (
            f"{cost['diodes']} 颗管　·　{cost['length_um'] / 1000:.2f} mm 走线　·　{cost['vias']} 过孔<br>"
            f"{signal['observations']} 次电气观测　·　最小裕量 {signal['min_margin_v']:.3f} V"
        )
    return f"""<article><div class="lead"><h3>{ARMS[arm]}</h3><b class="{"yes" if passed else "no"}">{outcome}</b></div>
        <div>{metrics}</div><div class="steps">{trace or "无可选方案，未调用预检。"}</div>
        {notes}<div class="end">{end}</div></article>"""


def render(summary):
    counts, actions = summary["totals"]["arms"], summary["decisions"]
    tiles, nav, panels = [], [], []
    for arm, title in ARMS.items():
        row = counts[arm]["regular"]
        tiles.append(
            f"<div><strong>{row['passed']}<small> / 6</small></strong>{title}<br>共 {row['probes']} 次预检</div>"
        )
    for key in orders.GROUPS:
        shown = key == "M2"
        nav.append(
            f'<button class="order" aria-controls="{key}" aria-pressed="{str(shown).lower()}">{key}</button>'
        )
        pairs = "　".join(_keys(k) for k in orders.pairs(key))
        title = "可行" if key not in ("M7", "M8") else "已知无解 · 转人工不算证明"
        block = "".join(_arm(a, actions[a][key]) for a in ARMS)
        panels.append(f"""<section id="{key}" {"" if shown else "hidden"}><h2>{key}　{title}</h2>
        <p>下列任一组合再加一键，均须能区分。<br><b>{pairs}</b></p>
        <div class="grid">{block}</div></section>""")
    return (
        TOP
        + "".join(tiles)
        + '</div><nav aria-label="切换工单">'
        + "".join(nav)
        + "</nav>"
        + "".join(panels)
        + BOTTOM
    )


TOP = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CopperLoop · 九键面板预检记录</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f3f3ec;color:#142d31;font:15px/1.65 system-ui,sans-serif}
main{width:min(1130px,93%);margin:3.5vh auto}header{display:flex;justify-content:space-between;align-items:center;
border-bottom:1px solid #9eafa9;font:600 13px monospace;letter-spacing:1.3px;padding-bottom:13px}
header span{color:#00705d}h1{font-size:clamp(26px,3.1vw,41px);margin:.55em 0 0;line-height:1.33}
p{margin:.5em 0 1.1em;color:#41585c}h2,h3{margin:0;font-size:20px}h3{font-size:18px}
.tiles,.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:12px}
.tiles>div{background:#15383b;color:white;padding:14px 19px;border-radius:6px}
.tiles>div:nth-child(2){background:#016953}strong{float:right;font:600 32px/1.6 monospace}small{font-size:16px;color:#d3e4df}
nav,.steps,.lead{display:flex;gap:6px;flex-wrap:wrap}nav{margin:23px 0}
button{cursor:pointer;color:inherit;border:1px solid #a7b8b1;font:600 15px monospace;border-radius:5px;min-height:37px;min-width:37px}
button:hover{border-color:#102a24}button:focus-visible{outline:3px solid #3464cf}
.order{background:transparent;flex:1 0 21px;max-width:82px}
.order[aria-pressed=true]{background:#15383b;color:#fff}.lead{justify-content:space-between;align-items:center;margin-bottom:8px}
article{border:1px solid #ccd6d1;padding:16px;border-radius:8px;background:#fff;font-size:14px;overflow-wrap:anywhere}
.yes{color:#006343}.no{color:#9a421d}.steps{margin:14px 0;align-content:start;min-height:82px}
.probe{background:#fce4d4;color:#7b3819;border-color:transparent}
.probe[data-ok="1"]{color:#005645;background:#ccf0e4}.probe[aria-pressed=true]{outline:2px solid #183531;outline-offset:1px}
.feedback{min-height:59px;font-weight:550}code{white-space:nowrap;letter-spacing:1px;font-size:14px}
.end{margin-top:12px;border-top:1px solid #d8e1de;padding-top:12px;color:#485e60;line-height:1.9}
footer{font-size:14px;margin:18px 0 26px;color:#435b5f}
@media(max-width:910px){.grid{grid-template-columns:1fr}.steps,.feedback{min-height:0}.tiles>div{padding:9px;font-size:13px}
strong{float:none;display:block;font-size:24px}.tiles{gap:5px}small{font-size:14px}}
@media(max-width:490px){.tiles>div{padding:8px 5px;font-size:12px}.order{flex:1 0 21%;max-width:none}header{font-size:11px}main{margin-top:16px}}
</style>
<main><header><span>COPPERLOOP / CHORD</span>V1.10.2</header>
<h1>给出冲突键，能修好几份设计？</h1>
<p>同一块九键面板，六张可行工单。前两种策略从相同的第一稿出发。两张无解工单单列，可在 M7、M8 查看。</p>
<div class="tiles">"""

BOTTOM = """
<footer>选择编号查看每次预检。橙色表示冲突，绿色表示通过。预检只用理想数字读数。交付还须通过 KiCad 和 ngspice 两档模型验收。<br>
三种策略均为确定性程序。联合求解在本地检查全部按键组合，额外计算量未配平。两轮复验按同一批工单统计一次。</footer></main>
<script>
const all=(s,e=document)=>Array.from(e.querySelectorAll(s));
all('nav button').forEach(b=>b.onclick=()=>{
 all('nav button').forEach(x=>x.setAttribute('aria-pressed',String(b===x)));
 all('section').forEach(s=>s.hidden=s.id!==b.getAttribute('aria-controls'));
});
all('article').forEach(a=>all('button',a).forEach((b,i)=>b.onclick=()=>{
 all('button',a).forEach(x=>x.setAttribute('aria-pressed',String(b===x)));
 all('.feedback',a).forEach((x,n)=>x.hidden=n!==i);
}));
</script></html>
"""
