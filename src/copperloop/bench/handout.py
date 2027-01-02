"""Self-contained revision receipt built from a replayed, byte-checked project."""

from html import escape

from ..multiplex import visual
from . import session

STYLE = """
*{box-sizing:border-box}body{margin:0;background:#f4f6f2;color:#17353a;font:15px/1.6 system-ui,"PingFang SC",sans-serif}
main{max-width:1100px;margin:auto;padding:24px}header,.row{display:flex;justify-content:space-between;align-items:center;gap:12px;flex-wrap:wrap}
header{padding-bottom:14px;border-bottom:1px solid #d5dfdd}
span,small,footer{color:#496465}code{font-size:12px;word-break:break-all}h1{margin:22px 0 6px;font-size:clamp(25px,3.3vw,36px)}
h2{font-size:18px;margin:6px 0 12px}p{margin:6px 0 14px}.grid{display:grid;grid-template-columns:1fr 1fr;gap:16px}
section{min-width:0;margin:12px 0;background:white;border:1px solid #d3dfdd;border-radius:13px;padding:18px}
svg{display:block;height:auto}table{width:100%;border-collapse:collapse}td,th{padding:8px 4px;border-bottom:1px solid #e1e8e6;text-align:left;font-size:14px}
th{font-weight:500;color:#4c6464}summary{cursor:pointer}
.ok{color:#00735f}.issue{color:#9d3916}.hold{background:#fff2db;padding:10px 14px;border-radius:7px;color:#6f4613}
@media(max-width:720px){.grid{grid-template-columns:1fr;gap:0}main{padding:14px}section{padding:12px;margin:7px 0}td,th{font-size:12px;padding:5px 2px}}
@media print{section{break-inside:avoid}body{background:white}main{padding:0}}
"""

NAMES = {
    "headroom": "上端留量",
    "span": "满量程下限",
    "gap": "净间隔",
    "legacy": "原引脚扰动",
    "fault": "限流",
    "thresholds": "解码阈值",
    "glitch": "脉冲偏移",
    "settle": "采样残差",
}


def events(receipt):
    desk = session.Desk(receipt["case"])
    rows = []
    for entry in receipt["accepted"]:
        tool = entry["tool"]
        result = desk.call(tool, entry["args"])
        if tool == "monitor_brief":
            name = "读取工单"
            status = "查看草稿"
        elif tool == "monitor_measure":
            test = result["test"]
            measure = test["reading"]
            name = (
                test["assembly"] + " 版 · " + ("标称" if test["scope"] == "nominal" else "容差端点")
            )
            problems = measure["failures"]
            status = "、".join(NAMES[k] for k in problems) + "超限" if problems else "自测未见超限"
            name += f" · {measure['corners']:,} 组"
        elif tool == "monitor_revise":
            name = "修改设计"
            status = "旧自测已失效"
        else:
            name = "结束会话"
            status = "已提交待审" if desk.outcome["action"] == "submit" else "转人工"
        rows.append(
            f"<tr><td>{len(rows) + 1}</td><td>{name}</td><td>{status}</td><td><code>{desk.head[:8]}</code></td></tr>"
        )
    return "".join(rows)


def card(title, design):
    shape, a, b, x, c = design["design"]
    text = "串联隔离" if shape == "isolated" else "对地分流"
    cuts = " / ".join(f"{value:.6f}" for value in design["thresholds"])
    return f"<section><h2>{title} · {text}</h2><p>R3 / R4 / R5 为 {a} / {b} / {x} kΩ，C1 为 {c} pF。</p>{visual.circuit(design['design'])}<small>固定阈值　{cuts}</small></section>"


def render(host):
    start = host.desk.brief["proposal"]
    end = host.desk.design
    title = escape(host.case)
    final = host.desk.outcome
    act = "已提交待审" if final["action"] == "submit" else "转人工，未导出项目"
    rows = []
    for tag, old in start["positions"].items():
        now = end["positions"][tag]
        state = f"工位 {old} → {now}" if old != now else f"工位 {old} 保留"
        a = visual.board(start["design"], old)
        b = visual.board(end["design"], now)
        rows.append(
            f'<section><h2>{tag} 版 · {state}</h2><div class="grid"><div>初稿{a}</div><div>最后一稿{b}</div></div></section>'
        )
    digest = escape(host.pin)
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none';style-src 'unsafe-inline'">
<title>CopperLoop · {title} 变更记录</title><style>{STYLE}</style>
<main><header><strong>CopperLoop / 自测记录</strong><small>v1.7.2　·　{title}</small></header>
<h1>双输入读口　{act}</h1><p class="hold">此页复核提交字节和已接受的自测操作。未运行原生验收，未批准修改原件。标称和端点估算均不检查铜层。</p>
<section><h2>操作与自测</h2><table><thead><tr><th>序号</th><th>操作</th><th>结果</th><th>版本</th></tr></thead>
<tbody>{events(host.receipt)}</tbody></table><p><small>同号重试只计一次，拒绝的命令不进入交付凭证。短版本号对应当前草稿。</small></p></section>
<div class="grid">{card("初稿", start)}{card("最后一稿", end)}</div>
{"".join(rows)}<footer>完整凭证 SHA-256　<code>{digest}</code><br>板图根据提交文件重建，省略地铜。所有负载均为开发工装假设。</footer></main></html>"""
