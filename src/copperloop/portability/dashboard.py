"""Offline, per-task separation of external scores and local file transfers."""

from html import escape

NOTES = {
    "ht-fer": "参考侧重放记录了构建隔离失败和功能未实现。只读文件系统错误属于另一次调试。",
    "pf-desk": "重放没有可解析的原生结果。无法从关键词确定是哪个工具失败。",
    "rf-tab": "两侧诊断均出现映射失败。临时目录的挂载选项只在另一题做过专门探测。",
    "ht-ktl": "空提交和参考解的验收都要求 UID 0。当前记录采用 65532，运行条件冲突。",
    "lw-dim": "参考侧仅记录基础设施错误。未定位子进程。",
    "sf-spk": "参考侧出现超时。无法从当前记录确定是哪个内部命令。",
    "ac-mx": "参考侧重放报告基础设施错误。唯一的运行时专门探针属于这份镜像。",
    "dw-hub": "已验证升级任务最终态。中间各阶段仍缺少独立验收。",
    "vp-aux": "两侧均符合预期。三道已通过题目之一，声明的评分身份与实际运行身份不同。",
    "rf-dock": "唯一使用 output 交付的任务。两侧均符合预期。",
}
LABELS = {"design": "新建", "upgrade": "升级", "change": "变更"}


def point(row):
    result = row["reward"]
    text = "未评分" if result is None else f"{result:g}"
    css = "pass" if row["matched"] else "unknown" if result is None else "partial"
    return f'<span class="{css}">{text}</span>'


def detail(task, r, marker):
    arm = r["formal"]
    config = r["contract"]
    notes = r["observations"]
    env = r["environment"]
    phrase = "成对通过" if r["calibrated"] else "待查"
    role = " · ".join(k for k in ("diagnostic", "setup", "runtime") if r[k] is not None) or "无"
    sources = " · ".join(notes["landlock_sources"]) or "未记录"
    timings = " / ".join(f"{arm[k]['seconds']:.3f}" for k in ("noop", "reference"))
    tools = " · ".join(f"{k} {v}" for k, v in env["tools"].items())
    info = {
        "交付目录": r["target"],
        "首轮来源": r["formal_source"],
        "首轮耗时（秒）": timings,
        "评分身份 · 声明 / 实际": config["verifier_user"] + " / 65532:65532",
        "阶段声明": " → ".join(config["steps"]) or "单次终评",
        "工具版本": tools,
        "补充观察": role,
        "Landlock 返回 38 的来源": sources,
        "本地标记复测": "两批一致" if marker["status"] == "confirmed" else "未确认",
        "题包 SHA-256": env["zip_sha256"],
        "构建镜像": env["image"],
    }
    items = "".join(f"<dt>{k}</dt><dd>{escape(v)}</dd>" for k, v in info.items())
    name = next(v for k, v in NOTES.items() if task.startswith(k + "-"))
    kind = r["category"]
    path = r["target"].removeprefix("/app/")
    return f"""<details data-kind="{kind}" data-ready="{int(r["calibrated"])}">
<summary><b>{task}</b><span>{LABELS[kind]}</span>{point(arm["noop"])}{point(arm["reference"])}<span>{path}</span><span>{phrase}</span></summary>
<div class="detail"><p>{name}</p><dl>{items}</dl></div></details>"""


HTML = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><title>CopperLoop · 外部验收记录</title>
<meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<style>
*{box-sizing:border-box}body{margin:0;background:#f4f6f8;color:#192d43;font:15px/1.6 system-ui,"PingFang SC",sans-serif}
main{max-width:1130px;margin:0 auto;padding:28px 4%}h1{margin:28px 0 5px;font-size:clamp(25px,4vw,38px);line-height:1.3;letter-spacing:-1px;text-wrap:balance}
p{margin:6px 0 16px}header,nav{display:flex;gap:8px;align-items:center;flex-wrap:wrap}header{border-bottom:1px solid #cfd7df;padding-bottom:15px;justify-content:space-between}header b{font-size:20px}
section{display:grid;grid-template-columns:repeat(3,1fr);gap:11px;margin:22px 0 26px}article{background:white;border-radius:10px;padding:16px;border:1px solid #dae0e7}article:first-child{background:#123f56;color:#fff}
strong{display:block;line-height:1.4;font-size:30px;font-weight:600}small,.muted,footer{color:#52667c;font-size:13px}article:first-child small{color:#d4e1e5}
nav{margin:14px 0}button{background:none;color:#192d43;border:1px solid #ccd4dd;border-radius:7px;font:inherit;font-size:14px;padding:6px 13px;cursor:pointer}
button[aria-pressed=true]{background:#192d43;color:white;border-color:#192d43}
button:hover{border-color:#192d43}.table{border:1px solid #dce2e8;border-radius:11px;background:white;overflow:hidden}
summary,.columns{display:grid;grid-template-columns:minmax(200px,2fr) 0.6fr 0.8fr 0.8fr 1fr 0.85fr;gap:9px;align-items:center;text-align:center;font-size:14px;padding:12px 17px}
summary{border-top:1px solid #e7ebef;cursor:pointer}summary::-webkit-details-marker{display:none}
summary b,.columns b{font-size:14px;text-align:left;font-weight:550}
summary b:before{content:'＋';margin-right:10px;color:#536d82}
details[open] summary b:before{content:'−'}summary:hover,details[open] summary{background:#f0f8fb}
.columns{background:#e7edf3;font-weight:600}summary span:nth-child(5){font:13px ui-monospace,monospace}
.pass,.unknown,.partial{border-radius:6px;font-weight:600;font-size:13px;padding:3px 0}
.pass{background:#e4f4ee;color:#146045}.unknown{background:#e9edf2;color:#4b6174}.partial{background:#fff1df;color:#9a4d16}
.detail{padding:8px 26px 20px;background:#f7fafc}.detail p{color:#0f5065}
dl{display:grid;grid-template-columns:160px 1fr;gap:6px;font-size:13px}dt{color:#506981}dd{margin:0;overflow-wrap:anywhere}
footer{margin-top:20px}#count{margin-left:auto}summary:focus-visible,button:focus-visible{outline:3px solid #cf7634;outline-offset:-3px}
@media(max-width:800px){summary,.columns{grid-template-columns:minmax(162px,2fr) 0.55fr 0.82fr 0.82fr;gap:5px;padding:11px 9px;font-size:13px}
summary span:nth-child(n+5),.columns span:nth-child(n+5){display:none}summary b,.columns b{font-size:12px;overflow-wrap:anywhere}summary b:before{margin-right:4px}
article{padding:12px}section{gap:7px}.detail{padding:10px 13px}dl{display:block}dd{margin:0 0 6px}.unknown{font-size:11px}}
@media(max-width:540px){main{padding:15px 3%}header b{font-size:16px}section{grid-template-columns:1fr 1fr}article:first-child{grid-column:1/-1}article:first-child strong{float:right}button{font-size:12px;padding:5px 7px}nav{gap:5px}summary,.columns{grid-template-columns:minmax(0,1.65fr) 32px 53px 53px;padding:10px 6px}#count{display:none}strong{font-size:25px}}
</style><main><header><b>CopperLoop</b><small>1.8.1　/　外部验收复核</small></header>
<h1>PCBA-Bench 的十道公开题，哪些能用于对照？</h1>
<p class="muted">同一环境中，空提交得 0 且参考解得 1 才算成对通过。点击任意一行查看两侧首轮记录和补充证据。</p>
<section>__CARDS__</section><nav><button data-group="all" aria-pressed="true">全部</button><button data-group="design">新建</button><button data-group="upgrade">升级</button><button data-group="change">变更</button><button data-group="blocked">只看待查</button><small id="count"></small></nav>
<div class="table"><div class="columns"><b>公开题号</b><span>类型</span><span>空提交</span><span>参考解</span><span>交付目录</span><span>评定</span></div>__ROWS__</div>
<footer>首轮数据只覆盖 Docker 最终验收。诊断、调试及运行时探针未并入正式成绩。标记演练只检查本地文件交接，未运行官方题包、参考解或评分器。当前页离线读取已验证记录，不能证明实物性能。</footer>
<script>
const all=s=>[...document.querySelectorAll(s)];
function pick(b){
 for(const e of all("button"))e.setAttribute("aria-pressed",e===b);
 const key=b.dataset.group;let n=0,c=0;
 for(const d of all("details")){d.hidden=!(key==="all"||key===d.dataset.kind||(key==="blocked"&&d.dataset.ready==="0"));if(!d.hidden){n++;c+=Number(d.dataset.ready)}}
 document.getElementById("count").textContent=c+" / "+n+" 成对通过"
}
for(const b of all("button"))b.onclick=()=>pick(b);
pick(all("button")[0]);
</script></main></html>"""


def save(report, out):
    t = report["totals"]
    totals = t["historical"]
    markers = t["marker_status"].get("confirmed", 0)
    tasks = report["ledger"]["tasks"]
    summary = " · ".join(
        f"{label} {t['by_category'][k]['paired']}/{t['by_category'][k]['tasks']}"
        for k, label in LABELS.items()
    )
    cards = [
        ("成对通过", f"{totals['paired']} / {len(tasks)}", summary),
        (
            "首轮未评分",
            f"{totals['missing']} / {totals['attempts']}",
            f"另有 {totals['partial']} 场参考解得到部分分",
        ),
        ("自建标记交接", f"{markers} / {len(tasks)}", "单列演练，不计入正式得分"),
    ]
    banner = "".join(
        f"<article><strong>{n}</strong>{title}<br><small>{hint}</small></article>"
        for title, n, hint in cards
    )
    rows = "".join(
        detail(k, r, report["transport"][k])
        for k, r in sorted(tasks.items(), key=lambda pair: (not pair[1]["calibrated"], pair[0]))
    )
    with out.open("x", encoding="utf-8") as f:
        f.write(HTML.replace("__CARDS__", banner).replace("__ROWS__", rows))
