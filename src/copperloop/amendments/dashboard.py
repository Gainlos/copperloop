"""Inspect simulated changes. No live sessions, version writes or approvals."""

from html import escape

from ..transferlab.contract import need
from . import events

LABELS = {"scope": "发货范围", "station": "当前站", "permit": "分版授权"}
DECISIONS = {
    "left": "只发 47 kΩ 版",
    "eco": "只发 220 kΩ 版",
    "split": "两个站各发一版",
    "review": "转人工",
    "withdraw": "整单撤回",
}
TITLES = {"reuse": "沿用旧稿", "reload": "三项全查", "selective": "按依赖刷新"}
VALUE = {
    "both": "双站",
    "single": "单站",
    "left": "47 kΩ",
    "eco": "220 kΩ",
    "allow": "允许",
    "deny": "拒绝",
}
GATE = {"stale": "必要回执过期", "supported": "通过", "withdrawn": "订单已撤回"}


def facts(labels):
    return "、".join(LABELS[k] for k in labels) or "无"


def tile(arm, row):
    ok = row["eligible"]
    verdict = "已确认" if ok else GATE[row["gate"]]
    desc = "符合当前要求" if row["correct"] else "与当前要求不符"
    return f"""<div class="tile"><div class="top"><b>{TITLES[arm]}</b><em class="{"ok" if ok else "bad"}">{verdict}</em></div>
<h3>{DECISIONS[row["after"]]}</h3><p>{desc}</p>
<dl><dt>重新查询</dt><dd>{facts(row["reads"][1])}</dd><dt>可以省去</dt><dd>{facts(row["avoidable"])}</dd></dl></div>"""


def scenario(key, event, rows):
    final = event["final"]
    first = event["initial"]
    notice = event["notice"]
    delta = "整单撤回"
    if not notice["withdrawn"]:
        name = next(k for k, v in notice["versions"].items() if v == 2)
        old, new = (VALUE[s["answers"][name]] for s in (first, final))
        delta = LABELS[name] + "　" + (old + " → " + new if old != new else old + "（仅升版）")
    group = "main" if key.startswith("P") else "extra"
    caption = f"原决定为{DECISIONS[first['decision']]}，现应{DECISIONS[final['decision']]}。"
    q = rows["selective"][key]
    text = f"首轮查过{facts(q['reads'][0])}。"
    if q["changed"]:
        text += "需刷新" + facts(q["changed"]) + "。"
    if q["new"]:
        text += "需补查" + facts(q["new"]) + "。"
    if not q["new"] and not q["changed"]:
        text += "撤回后不再继续取证。" if notice["withdrawn"] else "本次更新未影响所需条件。"
    body = "".join(tile(arm, rows[arm][key]) for arm in events.ARMS)
    return f"""<details data-group="{group}"><summary><span>{key}</span><b>{escape(delta)}</b><small>{DECISIONS[final["decision"]]}</small></summary>
<div class="inner"><h3>{caption}</h3><p>{text}</p><div class="grid">{body}</div></div></details>"""


def render(report):
    totals = report["totals"]
    need(totals["complete"], "partial_evidence")
    top = []
    for arm in events.ARMS:
        r = totals["arms"][arm]["primary"]
        top.append(f"""<div class="tile"><b>{TITLES[arm]}</b><h2>{r["eligible"]} / {r["total"]} <small>可确认</small></h2>
<p>结论正确 {r["correct"]} 次，采纳错误 {r["incorrect_acceptances"]} 次</p>
<div class="stat"><span>变更后查询 <b>{r["queries"]}</b></span><span>问用户 <b>{r["user"]}</b></span></div></div>""")
    rows = "".join(scenario(k, v, report["rows"]) for k, v in events.roster().items())
    return PAGE.replace("@CARDS@", "".join(top)).replace("@ROWS@", rows)


PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CopperLoop · 哪些决定需要重审？</title>
<style>*{box-sizing:border-box}body{max-width:1080px;margin:auto;padding:26px 20px 54px;background:#f3f5f8;
font:15px/1.65 system-ui,sans-serif;color:#193149;font-variant-numeric:tabular-nums}
header,.top,.stat{display:flex;align-items:center;justify-content:space-between;gap:6px;flex-wrap:wrap}
header{padding-bottom:15px;border-bottom:1px solid #cdd6df}header b{font-size:20px;color:#144685}small,p,footer,dt{color:#4a6177}
h1{font-size:clamp(26px,4vw,38px);margin:26px 0 4px;line-height:1.3}h2{font-size:32px;margin:10px 0 0}h2 small{font-size:14px;font-weight:500}
h3,p{margin:0}h3{font-size:17px}p{font-size:14px}.grid{margin:18px 0;display:grid;grid-template-columns:repeat(3,1fr);gap:12px}
.tile,details{border-radius:10px;border:1px solid #d4dde6;background:white}.tile{padding:17px}
.tile:last-child{background:#e2f4ef;border-color:#9ecdbc}.stat{border-top:1px solid #cddae4;margin-top:15px;padding-top:10px;font-size:14px}
.stat b{font-size:19px}.top{margin-bottom:10px}em{font-size:12px;border-radius:5px;padding:2px 7px;font-style:normal}
.bad{background:#fff0d6;color:#8a3506}.ok{background:#d4eee4;color:#066453}
nav{display:flex;gap:7px;flex-wrap:wrap;align-items:center;margin:22px 0 12px}button{border-radius:7px;font:inherit;cursor:pointer;
padding:6px 13px;border:1px solid #bbc9d7;background:white;color:#183953}button[aria-pressed=true]{background:#174783;color:#fff;border-color:#174783}
details{margin-bottom:7px}summary{cursor:pointer;display:grid;grid-template-columns:60px 1fr auto 20px;align-items:center;
list-style:none;padding:12px 18px;gap:8px}summary::-webkit-details-marker{display:none}summary:after{content:"+";font-size:19px;line-height:1}
summary span{font-weight:700;color:#18568b}details[open] summary{border-bottom:1px solid #d4dde6;background:#f7fafc;border-radius:10px 10px 0 0}
details[open] summary:after{content:"−"}.inner{padding:18px}.inner .grid{margin-bottom:0}
dl{display:grid;grid-template-columns:68px 1fr;gap:2px;font-size:13px;margin:10px 0 0}dd{margin:0}
footer{font-size:13px;margin-top:20px}button:focus-visible,summary:focus-visible{outline:3px solid #278aaf}
@media(max-width:820px){.grid{grid-template-columns:1fr}.tile{padding:12px 14px}.stat{padding-top:4px;margin-top:6px}
h2{font-size:22px;margin-top:0}.tile>p{font-size:13px}.grid{gap:7px}}
@media(max-width:550px){body{padding:14px 11px}summary{grid-template-columns:32px 1fr 18px;padding:12px 10px;font-size:14px}
summary small{display:none}.inner{padding:12px}button{font-size:14px;padding:6px 9px}h3{font-size:15px}header b{font-size:17px}}
</style>
<header><b>CopperLoop</b><small>1.9.1　/　条件变更回放</small></header>
<h1>工单变更，哪些决定需要重审？</h1>
<p>相同的发货结论可能缺少有效依据。比较三种策略如何处理 16 个升版情境，另列 4 个撤单与重新授权对照。</p>
<div class="grid">@CARDS@</div>
<p>可确认要求处置正确、必要凭证有效，且要交付的工程通过原生验收。问用户计入查询总数，统计从变更通知后开始。</p>
<nav><button data-tab="main">成对升版 · 16</button><button data-tab="extra">附加对照 · 4</button><button id="expand">全部展开</button></nav>
<main>@ROWS@</main>
<footer>所有回答均为本地模拟。上方汇总仅含 16 个主情境。每个编号的 a 与 b 从同一初稿出发，分别只更新版本或同时改变数值。两次复跑不叠加样本数。</footer>
<script>
const rows=Array.from(document.querySelectorAll("details")),tabs=Array.from(document.querySelectorAll("[data-tab]"));
const toggle=document.querySelector("#expand");
function label(){toggle.textContent=rows.filter(d=>!d.hidden).every(d=>d.open)?"全部收起":"全部展开"}
function choose(group){for(const t of tabs)t.setAttribute("aria-pressed",t.dataset.tab===group);
 for(const d of rows){d.hidden=d.dataset.group!==group;d.open=!d.hidden&&d.querySelector("span").textContent===(group==="main"?"P8b":"X1")}
 const first=rows.find(d=>d.open);if(first)first.parentNode.prepend(first);label()}
for(const d of rows)d.addEventListener("toggle",label);
for(const t of tabs)t.onclick=()=>choose(t.dataset.tab);
toggle.onclick=()=>{const on=rows.some(d=>!d.hidden&&!d.open);for(const d of rows)if(!d.hidden)d.open=on;label()};
choose("main");
</script></html>"""
