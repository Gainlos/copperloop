"""Standalone drill-down into comparable wire costs and conflict witnesses."""

LABELS = {
    "first": "首个可行解",
    "separate": "逐组检查",
    "keep": "保留接线",
    "lower": "下界首选",
    "shortlist": "下界前六",
    "diverse": "六类接法",
}
ORDER = ("first", "lower", "shortlist", "diverse", "separate", "keep")


def scans(item):
    signal = item["ideal"]
    if signal is None:
        return "实际读数未通过"

    def label(k):
        return " + ".join("K" + str(n) for n in signal[k])

    return f"{label('first')} 和 {label('second')} 同为 <code>{signal['bits']}</code>"


def card(arm, result, bound, rank):
    label = LABELS[arm]
    if result["status"] != "delivered":
        text = {"no_solution": "两管无解 · 证据已复核", "needs_redesign": "需换接线 · 未交付"}.get(
            result["status"]
        )
        if not text:
            text = scans(result)
        return f"<article><div><b>{label}</b><span>{text}</span></div></article>"
    cost = result["cost"]
    line = cost["length_um"] / 1000
    value = result["quality"]
    gap = value - bound
    bar = 100 * gap / max(1, rank)
    dots = "".join(
        f'<i class="{"selected" if k == value else ""}">{k}</i>' for k in result["attempted_costs"]
    )
    return f'<article><div><b>{label}</b><span>{line:.2f} mm · {cost["vias"]} 过孔 · {cost["diodes"]} 管</span><strong>{value}</strong></div><div class="track"><em style="width:{bar:.3f}%"></em></div><div class="dots"><span>比下界多 {gap} 格</span><div>{dots}</div></div></article>'


def panel(k, row):
    groups = "、".join("K" + str(a) + " + K" + str(b) for a, b in row["groups"])
    cert = row["certificate"]
    title = f"<h2>{k} <span>共 {row['actions']} 种动作</span></h2><p>{groups}</p>"
    if cert:
        lead = f"<aside>限制内无解。每个布局均有至少一对动作无法区分。独立检查覆盖 {cert['layouts']:,} 类布局 × {cert['options']} 种正向装配。反向管连单键与空闲也无法区分。</aside>"
    else:
        lead = f"<aside>至少 {row['exact']['minimum']} 颗二极管。此时有 {row['exact']['counts'][row['exact']['minimum']]:,} 套带行列编号的可行接法。忽略障碍的最低线长为 {row['bound']} 格。</aside>"
    rank = max([v.get("lower_gap") or 0 for v in row["outcomes"].values()])
    cards = "".join(card(a, row["outcomes"][a], row["bound"], rank) for a in ORDER)
    hidden = "" if k == "M5" else " hidden"
    return f'<section id="{k}"{hidden}>{title}{lead}<div class="grid">{cards}</div></section>'


def render(data):
    totals = data["totals"]["arms"]
    scores = "".join(
        f"<div>{LABELS[a]}<b>{totals[a]['quality']:,}</b><span>{totals[a]['routes']} 次布线</span></div>"
        for a in ORDER[:4]
    )
    tabs = "".join(
        f'<button aria-controls="{k}" aria-pressed="{str(k == "M5").lower()}">{k}</button>'
        for k in data["records"]
    )
    panels = "".join(panel(k, v) for k, v in data["records"].items())
    return PAGE.replace("@SCORES", scores).replace("@TABS", tabs).replace("@PANELS", panels)


PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>CopperLoop · 多组和弦</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f5f4ee;color:#183833;font:15px/1.65 system-ui,sans-serif}main{width:min(1040px,93%);margin:32px auto}
header,article div,.fig,nav{display:flex;align-items:center;justify-content:space-between;gap:12px}
header{padding-bottom:12px;border-bottom:1px solid #bac8c0;font:650 13px ui-monospace,monospace}
h1{font-size:clamp(27px,3.9vw,42px);margin:26px 0 5px;line-height:1.3;letter-spacing:-.035em}p{color:#49625b;margin:4px 0 14px}
.fig{background:#133f39;color:#f6fffa;border-radius:12px;padding:20px 4%;text-align:left;justify-content:space-around}.fig span{font-size:13px;color:#cee4d6}.fig b{display:block;color:#e1f6b3;font:600 32px ui-monospace,monospace;margin:4px 0}
nav{gap:8px;margin:20px 0 14px}button{flex:1;padding:12px 0;border:1px solid #bdd0c7;background:white;color:inherit;border-radius:8px;cursor:pointer;font:650 16px ui-monospace,monospace}
button[aria-pressed=true]{background:#1c574b;color:white}button:focus-visible{outline:3px solid #c98540}
section{background:white;padding:22px 26px;border-radius:12px}h2{margin:0;font-size:21px}h2 span{font-size:15px;margin-left:10px}
aside{color:#184639;background:#eaf1dc;padding:12px 16px;border-radius:7px;margin:12px 0}
.grid{display:grid;grid-template-columns:1fr 1fr;column-gap:30px}
article{border-top:1px solid #dce4df;padding:15px 0;min-width:0}
article span,footer{font-size:13px;color:#48625a}article strong{font:700 23px monospace}
.track{background:#e5eee7;height:6px;border-radius:5px;margin:12px 0}.track em{height:100%;background:#bc6e3a;border-radius:5px}
.dots div{gap:4px;flex-wrap:wrap}i{padding:3px 5px;background:#f1f3f0;border-radius:4px;font:500 12px monospace}
i.selected{background:#d2eee1;color:#0e4134;font-weight:bold}footer{margin:16px 0}
@media(max-width:825px){.grid{grid-template-columns:1fr}section{padding:16px}main{margin:15px auto}article div{flex-wrap:wrap}nav{gap:4px}}
@media(max-width:540px){.fig,nav{display:grid;grid-template-columns:1fr 1fr}.fig{text-align:center}.fig b{font-size:25px}nav{grid-template-columns:repeat(4,1fr)}article strong{font-size:19px}header{font-size:11px}}
</style>
<main><header><span>COPPERLOOP / CHORD</span><span>1.10.1 · 联合验收</span></header>
<h1>多组快捷键，共用一张键表</h1>
<p>4 种联合策略都通过了 6 张可行工单，另 2 张有无解证明。下方比较同一批可行订单的总成本，越低越好。</p>
<div class="fig">@SCORES</div>
<nav aria-label="选择工单">@TABS</nav>
@PANELS
<footer>每格线长 1.27 mm，每个过孔另计 18 格。橙条表示超出无障碍下界的代价，同单内按最大差值缩放。数字块是各次布线成本，绿色标出最小值。成本用于比较策略，不是实际报价。全部为同一款面板的已知工单。</footer></main>
<script>for(const b of document.querySelectorAll("button"))b.onclick=()=>{for(const item of document.querySelectorAll("button"))item.setAttribute("aria-pressed",String(item===b));for(const s of document.querySelectorAll("section"))s.hidden=b.getAttribute("aria-controls")!==s.id}</script></html>"""
