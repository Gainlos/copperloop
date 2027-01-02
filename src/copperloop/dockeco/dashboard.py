"""Keep paired external outcomes and component sensitivity on distinct axes."""

import json


def _trial(row):
    n = row["batch"]
    order = "原版先测" if n == 1 else "改版先测"
    grades = [row["scores"][k] for k in ("noop", "reference", "original", "modified")]

    def cell(score):
        return "未评分" if score is None else f"{score:g}"

    return (
        f"<tr><td>第 {n} 批<br><small>{order}</small></td>"
        + "".join(f"<td>{cell(x)}</td>" for x in grades)
        + "</tr>"
    )


def render(policy, data):
    s = data["summary"]
    d = s["decisions"]
    v = s["voltage"]
    selected = policy["build"]["selection"]
    new = selected["metrics"]["nominal_pf"] / 1e6
    paired = "".join(_trial(x) for x in s["trials"])
    deltas = [x["delta"] for x in s["trials"]]
    label = "两批分差均为 0" if deltas == [0, 0] else "按批次比较"
    return (
        BASE
        + f"""
    <h1>只换一颗电容，电路表现如何？</h1>
    <p>笔座 C2 从 22 µF 换到 100 µF。原理图、板上料号和采购表同步变更，布线、层叠与主机配置保持一致。</p>
    <main><section><div class="line"><h2>公开题终评</h2><b>{label}</b></div>
    <table><thead><tr><th>顺序</th><th>空提交</th><th>参考解</th><th>原版</th><th>改版</th></tr></thead>
    <tbody>{paired}</tbody></table>
    <p>同一款公开产品，交换验收先后顺序。两版运行同一外部评分脚本和相同的独立容器配置。</p></section>
    <section><div class="line"><h2>本地电源假设</h2><b>新增 {v["gained"]} 组符合</b></div>
    <p>下列数字仅计入电源响应前端电压在要求区间内的场景。</p>
    <div class="metric">原版　67 µF　<b>{v["before"]} / {v["count"]}</b></div>
    <div class="track"><div style="width:{v["before"] / v["count"] * 100:.3f}%"></div></div>
    <div class="metric">改版　{new:g} µF　<b>{v["after"]} / {v["count"]}</b></div>
    <div class="track new"><div style="width:{v["after"] / v["count"] * 100:.3f}%"></div></div>
    <p>仍有 12 组越界。有效容量为标称的 25%，升载后调节器延迟 20 µs 才响应。</p></section></main>
    <section><h2>电容加上偏压后，实际能用多少？</h2>
    <p>按三星公开的 25 °C 典型曲线估算。选择电容两端的直流电压，再改变假设的响应延迟。比较两版与额外叠加负公差的改版。</p>
    <div class="chooser"><div class="buttons">
    <button aria-pressed="false" data-i="0">3.135 V</button><button aria-pressed="true" data-i="1">3.300 V</button>
    <button aria-pressed="false" data-i="2">3.465 V</button></div>
    <label>响应延迟 <output id="delay"></output><input type="range" aria-label="延迟微秒数" min="5" max="24" step=".5" value="20"></label></div>
    <div id="readings" aria-live="polite"></div><p id="minimum"></p>
    <p>22 µF 和 100 µF 的测试信号为 120 Hz、0.5 V，1 µF 的条件为 1 kHz、1 V。相加仅用于量级对照。负公差按比例叠加属于压力假设，无法替代高温、直流偏压与动态响应实测。</p></section>
    <footer><b>选型过程</b>　{d["rows"]} 种电容 → {d["eligible"]} 个兼容料号 → {d["combinations"]:,} 种组合 → {d["feasible"]} 种满足模型条件 → {d["histogram"]["1"]} 种只换一件。选择在查阅典型曲线和外部验收之前已锁定。无大模型盲测。</footer>
    <script>const estimates={json.dumps(data["estimates"])},perTen={v["required_uf"]};
    """
        + SCRIPT
    )


BASE = """<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CopperLoop · 笔座换件复验</title><style>
*{box-sizing:border-box}body{margin:0 auto;padding:26px 0 12px;width:min(93%,1100px);background:#f0f3f1;font:15px/1.6 system-ui,sans-serif;color:#143638}
header,.line,.chooser,.metric{display:flex;align-items:center;justify-content:space-between;gap:8px;flex-wrap:wrap}
header{font:600 13px monospace;letter-spacing:1px;color:#006655;padding-bottom:16px;border-bottom:1px solid #9dafac}
h1{font-size:clamp(26px,3vw,38px);margin:15px 0 0;line-height:1.45}h2{font-size:18px;margin:0}
p,footer{color:#4b6163;font-size:14px;margin:8px 0 16px}p:last-child{margin-bottom:0}
main{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:14px;margin-bottom:14px}
section{border-radius:9px;background:white;border:1px solid #c9dbd4;padding:21px}
.line b{color:#066b56}.track{background:#e9efed;height:10px;border-radius:4px;margin:6px 0 13px}
.track div{background:#60938d;height:100%;border-radius:4px}.new div{background:#086657}
table{border-collapse:collapse;width:100%;margin:14px 0 8px}td,th{padding:8px 0;border-bottom:1px solid #dce7e3;text-align:center;font-variant-numeric:tabular-nums}
th,small{font-size:13px;color:#445f60}td:first-child,th:first-child{text-align:left}td:nth-last-child(-n+2){font-weight:700}
.chooser{margin:14px 0}label{display:flex;align-items:center;flex-wrap:wrap;gap:9px}
button{border:1px solid #becfc9;background:white;color:#163b39;cursor:pointer;font:600 14px monospace;border-radius:5px;padding:10px}
button[aria-pressed=true]{background:#143b3a;color:white}input{width:190px;accent-color:#106452}output{font-weight:700}
#readings{display:grid;grid-template-columns:repeat(3,1fr);gap:8px}#readings div{border-radius:5px;padding:15px}
#readings b{display:block;font:600 25px/1.8 monospace}.no{background:#fce8d9;color:#87370c}.yes{background:#e2f1ea;color:#105c4c}
#minimum{font-weight:650;color:#133f3d}footer{margin-top:14px}
@media(max-width:805px){main{grid-template-columns:1fr}section{padding:15px}}
@media(max-width:550px){header{font-size:11px}body{padding-top:16px}#readings{grid-template-columns:1fr}
#readings div{padding:12px}#readings b{font-size:20px}button{font-size:12px;padding:9px 6px}input{width:100%}
label{width:100%}th,small{font-size:12px}td{font-size:14px}h1{font-size:24px}}
</style><header><span>COPPERLOOP / DOCK ECO</span>1.11.2</header>"""

SCRIPT = """
const buttons=[...document.querySelectorAll("button")], track=document.querySelector("input");let selected=1;
function paint(){
 const record=estimates[selected],min=perTen*Number(track.value)/10;
 document.getElementById("delay").textContent=Number(track.value).toFixed(1)+" µs";
 document.getElementById("minimum").textContent="在升载压力条件下，模型要求至少 "+min.toFixed(2)+" µF 有效电容。";
 const list=[["原版 · 典型",record.old_uf],["改版 · 典型",record.revised_uf],["改版 · 叠加负公差",record.revised_with_tolerance_uf]];
 document.getElementById("readings").replaceChildren(...list.map(([name,value])=>{
 const el=document.createElement("div"),b=document.createElement("b");el.textContent=name;b.textContent=value.toFixed(2)+" µF";
 el.append(b,(value>=min?"余量 ":"不足 ")+Math.abs(value-min).toFixed(2)+" µF");el.className=value>=min?"yes":"no";
 return el;}));
}
buttons.forEach(b=>b.onclick=()=>{selected=Number(b.dataset.i);buttons.forEach(o=>o.setAttribute("aria-pressed",String(b===o)));paint()});
track.oninput=paint;paint();
</script></html>"""
