"""Portable, read-only order drill evidence. No database or live tokens included."""

from html import escape

NAMES = {
    "left": ("01", "单站发货", "两进程竞争后重连", "已导出"),
    "split": ("02", "双站分版", "收回分版许可，随后重新允许", "已导出"),
    "reject": ("03", "低功耗站", "工程合格，宿主拒绝交付", "已拒绝"),
    "cancel": ("04", "撤回工单", "首稿提交后整单撤回", "已撤回"),
}
ACTIONS = {"left": "左站装配", "eco": "低功耗装配", "review": "转人工", "split": "双料号分版"}
BLOCK = {
    "second": "再次导出",
    "late": "追撤已交付副本",
    "revoked": "使用被撤销的许可",
    "restored": "恢复原值后套用旧凭证",
    "prior": "用首版凭证批准第三版",
    "swap": "交换两站 BOM",
    "mixed": "混入单站旧索引",
    "extra": "附加未审阅文件",
    "rejected": "重用被拒凭证",
    "resurrect": "恢复已撤回工单",
    "inspect": "验收已撤回草稿",
}


def panel(name, run, data):
    _, title, lead, state = NAMES[name]
    steps = "".join(
        f"<li><small>第 {i} 版</small><b>{ACTIONS[t['action']]}</b><span>本版记账 {t['spent']} 次</span></li>"
        for i, t in enumerate(run["trials"], 1)
    )
    boxes = ""
    if run["race"]:
        race = run["race"]
        boxes = f'<p class="tip">{race["processes"]} 个独立进程，{race["contenders"]} 方并发，{race["conflicts"]} 次冲突。两次同号重发都取回原答复，范围和站点查询共计 {race["spent"]} 次。</p>'
    if run["stages"]:
        mark = run["stages"][-1]["result"]
        checks = data["evidence"][mark]
        cards = "".join(
            f'<div class="assembly"><strong>{ACTIONS[tag]}</strong><code>{escape(row["part_number"])}</code><span>指定负载通过 · 交换负载失败</span></div>'
            for tag, row in checks["stations"].items()
        )
        boxes += f'<h3>独立验收 · {len(run["stages"])} 次整包检查</h3><div class="grid">{cards}</div><details><summary>交付包与原生记录指纹</summary><code>package / {checks["package_sha256"]}</code><code>record / {mark}</code></details>'
    else:
        boxes += '<p class="tip">撤回发生在原生验收之前。没有合格判定，也没有导出副本。</p>'
    rows = "".join(
        f'<div class="row"><span>{BLOCK[k]}</span><code>{v}</code></div>'
        for k, v in sorted(run["blocked"].items())
    )
    return f'<section id="{name}" {"hidden" if name != "split" else ""}><div class="top"><h2>{title}</h2><b>{state}</b></div><p>{lead} · {run["total"]} 次操作 · {run["interruptions"]} 次询问分版许可</p><ol>{steps}</ol>{boxes}<h3>已拦截的操作与文件</h3>{rows}</section>'


def render(result, data):
    cards = "".join(
        f"<div><b>{result[key]}</b><span>{title}</span></div>"
        for key, title in (
            ("orders", "工单"),
            ("exported", "导出"),
            ("blocked_checks", "拦截检查"),
            ("distinct_projects", "不同设计"),
        )
    )
    nav = "".join(
        f'<button aria-controls="{k}" aria-pressed="{str(k == "split").lower()}"><span>{v[0]}</span>{v[1]}</button>'
        for k, v in NAMES.items()
    )
    panels = "".join(panel(k, data["runs"][k], data) for k in NAMES)
    return _PAGE.replace("@CARDS", cards).replace("@NAV", nav).replace("@PANELS", panels)


_PAGE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>CopperLoop · 工单复核</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f5f3eb;color:#152e30;font:16px/1.6 system-ui,sans-serif}
main{width:min(1010px,92%);margin:auto;padding:34px 0}
header,.top,.row,nav,.fig{display:flex;gap:12px;justify-content:space-between;align-items:center}
header{font:700 14px ui-monospace,monospace;letter-spacing:.06em;border-bottom:1px solid #aab9ae;padding-bottom:15px}
h1{font-size:clamp(30px,4vw,46px);line-height:1.15;letter-spacing:-.03em;margin:34px 0 16px}
p,footer{color:#476162;margin:5px 0 18px}
.fig{background:#103e3c;color:#fffef6;border-radius:12px;gap:0;margin:24px 0}
.fig div{flex:1;display:flex;align-items:center;justify-content:center;gap:14px;padding:14px 0}
.fig b{font:600 32px ui-monospace,monospace;color:#eaf8b5}
nav{justify-content:flex-start;gap:4px}button{background:none;border:0;border-radius:9px 9px 0 0;padding:14px 22px;font:inherit;font-weight:650;color:#31595a;cursor:pointer}
button[aria-pressed=true],section{background:#fff; color:#112c30}button span{color:#477961;font:500 13px ui-monospace,monospace;margin-right:10px}
section{border-radius:0 0 12px 12px;padding:24px 32px 28px}.top b{background:#e5efde;color:#234c30;border-radius:6px;padding:5px 12px;font-size:14px}h2{margin:0;font-size:25px}h3{margin:20px 0 10px;font-size:17px}
.grid,ol{display:grid;grid-template-columns:repeat(auto-fit,minmax(min(206px,100%),1fr));gap:12px;padding:0}
li,.assembly,.tip{display:grid;padding:14px 18px;background:#f3f6f4;gap:5px;border-radius:6px}
li b{font-size:19px}li small{font-weight:650;color:#497261}
li span,.assembly span,footer,.row,details{font-size:14px}
.assembly{background:transparent;border:1px solid #cbd9cf}
code{font:13px/1.5 ui-monospace,monospace;overflow-wrap:anywhere;display:block;color:#476162}
summary{cursor:pointer;padding:4px 0}.row{border-top:1px solid #d9e1df;padding:8px 0}
footer{margin:20px 0}
@media(max-width:690px){header{font-size:12px}.fig div{flex-direction:column;gap:2px;font-size:13px}.fig b{font-size:23px}section{padding:18px 14px}nav{display:grid;grid-template-columns:1fr 1fr}button{padding:8px 1px;font-size:14px}.row{display:block}.row code{font-size:12px}h2{font-size:21px}}
</style>
<main><header><span>COPPERLOOP / C7</span><span>1.9.2 · 离线回放</span></header>
<h1>工单变更后，还能发货吗？</h1>
<p>查看每轮提案、两站装配验证与拦截原因。两批演练结果一致，下列次数按单批计算。</p>
<div class="fig">@CARDS</div><nav aria-label="工单">@NAV</nav>@PANELS
<footer>本地规则客户端与模拟宿主 · 每批核验 9 次工程、18 次负载。仅回看已归档记录，无法在此页面批准或修改工单。没有模型调用和实物测量。</footer></main>
<script>const tabs=document.querySelectorAll("button");for(const t of tabs)t.onclick=()=>{for(const b of tabs)b.setAttribute("aria-pressed",String(b===t));for(const s of document.querySelectorAll("section"))s.hidden=s.id!==t.getAttribute("aria-controls")}</script></html>"""
