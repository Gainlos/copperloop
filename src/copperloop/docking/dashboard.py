"""Compare the two sealed attempts and decode a hypothetical signed measurement."""

from html import escape

LABELS = ("空提交", "作者参考解", "CopperLoop 设计")
STATUS = {"timeout": "超时", "unscored": "无有效分数"}


def batch(number, row):
    lines = []
    for label, item in zip(LABELS, row["runs"], strict=True):
        if item["status"] == "scored":
            v = item["reward"]
            result = f"{v:.4f}".rstrip("0").rstrip(".")
            pair = " / ".join(map(str, item["pair"]))
        else:
            v = 0
            result = STATUS[item["status"]]
            pair = "—"
        lines.append(f"""<div class="item"><div>{label}<small>{item["elapsed_ms"] / 1000:.2f} 秒</small></div>
          <div class="bar"><i style="width:{100 * v}%"></i></div><b>{result}</b>
          <small class="pair">{pair}</small></div>""")
    return (
        f'<article id="batch{number}" {"" if number == 1 else "hidden"}>'
        + "".join(lines)
        + "</article>"
    )


def render(policy, data):
    r = data["readback"]
    adc = r["adc"]
    result = data["aggregate"]
    board = policy["receipt"]
    names = "".join(
        f"<li>{escape(f['name'])}<code>{f['size']:,} B</code></li>" for f in board["files"]
    )
    checks = policy["checks"]
    warnings = checks[1]["drc"]["warning"]["lib_footprint_mismatch"]
    observed = sorted(
        {h for row in data["records"] for x in row["runs"] for h in x.get("hints", [])}
    )
    diagnostics = "、".join(escape(x) for x in observed)
    note = f"脱敏日志命中 {diagnostics}。关键词无法定位失分原因。" if observed else ""
    if result["repeat_agreement"]:
        score = result["batches"][0]["example"]
        verdict = f"两批均得 {score:g} 分"
    else:
        verdict = "两批需分别查看"
    panels = "".join(batch(i + 1, row) for i, row in enumerate(data["records"]))
    return (
        HEAD
        + f"""
    <h1>笔座电流监测板</h1>
    <p>PCBA-Bench 公开开发题　/　rf-dock-v0.1-design　/　1 款产品</p>
    <div class="layout">
    <section class="wide">
    <div class="line"><h2>外部终评</h2><div role="group" aria-label="评测批次">
     <button aria-controls="batch1" aria-pressed="true">第一批</button>
     <button aria-controls="batch2" aria-pressed="false">第二批</button>
    </div></div>
    <h3>{verdict}</h3>
    <p>对照校准 {result["calibrations"]}/2　·　有效计分 {result["observed"]}/6　·　右栏显示双份分值</p>
    {panels}
    <p>{note} 独立方案耗时含两版原生检查，不能直接拿来比较解题速度。</p>
    </section>
    <section class="dark">
    <h2>图板核验</h2>
    <h3>{r["parts"]} 件　{r["segments"]} 段　{r["vias"]} 孔</h3>
    <p>四层板 · 50 × 24 mm · 厚 {r["thickness_um"] / 1000:g} mm<br>
    逐引脚核验连接，再用 KiCad 重新铺铜。两版均无电气错误、未接或图板差异。</p>
    <div class="key">KiCad {checks[0]["version"]}　无告警</div>
    <div class="key">KiCad {checks[1]["version"]}　{warnings} 项封装库差异</div>
    <p>本地规则通过不能保证外部功能得分。</p>
    </section>
    <section>
    <h2>从电流到主机读数</h2>
    <p>拖动滑块查看无噪声、无偏差时的理论读数。这里只演示已交付的取样配置。</p>
    <label for="current">笔端电流 <output id="amount" for="current"></output></label>
    <input id="current" type="range" min="25" max="250" step="1" value="250">
    <div class="ends"><span>待机 25 mA</span><span>充电 250 mA</span></div>
    <div id="reading" aria-live="polite"></div>
    <p>差分通道 AIN0 − AIN1 · {adc["bits"]} 位 · 每码 {adc["lsb_ua"]} µA。主机去掉低四位填充，再按取样电阻换算。</p>
    </section>
    <section class="files"><h2>工程交付</h2><ul>{names}</ul>
    <details><summary>查看文件集合摘要</summary><code>{board["binding_sha256"]}</code></details>
    </section></div>
    <footer>公开题开发校准 · 手写程序生成 · 未使用付费模型 · 无实物测试。容器均以非 root 身份运行，区别于作者指定的评分身份。两次复验只计为同一项设计。</footer>
    <script>const ohm={adc["shunt_mohm"]}/1000, step={adc["lsb_ua"]}/1000;
    """
        + FOOT
    )


HEAD = """<!doctype html>
<html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>笔座电流监测板 · CopperLoop</title>
<style>
*{box-sizing:border-box}body{background:#f0f3f2;color:#132d31;font:15px/1.6 system-ui,sans-serif;margin:0}
main{margin:26px auto;width:min(92%,1110px)}header,.line,.ends,li,label,.read{display:flex;justify-content:space-between;align-items:center;gap:5px}
header{font:700 14px monospace;color:#17644e;letter-spacing:.1em;border-bottom:1px solid #b3c7c2;padding:8px 0 14px}
h1{margin:17px 0 0;font-size:clamp(27px,4vw,38px);line-height:1.2}h2{margin:0;font-size:18px}h3{margin:11px 0 0;font-size:27px;font-weight:650}
p,footer{color:#486061;margin:8px 0 14px;font-size:14px}p:last-child{margin-bottom:0}
footer{padding:9px 0}.layout{display:grid;grid-template-columns:minmax(0,1.6fr) minmax(0,1fr);gap:14px}
section{padding:22px 24px;border-radius:8px;border:1px solid #d4dedb;background:white}
button{border:none;padding:8px 12px;border-radius:5px;font:inherit;font-size:14px;background:#ecf1ee;color:inherit;cursor:pointer}
button[aria-pressed=true]{color:white;background:#153c37}.item{display:grid;align-items:center;gap:10px;grid-template-columns:155px 1fr 74px 88px;padding:9px 0;border-top:1px solid #e4eceb}
.bar{background:#ebf1ed;height:10px;border-radius:3px}.bar i{display:block;height:100%;background:#288775;border-radius:3px}
small,.ends{font-size:13px;color:#546e6c;display:block}.pair,.item b{text-align:right}
.item:last-child .bar i{background:#bc662c}.item:last-child b{color:#98481f}
.dark{background:#113c39;color:#fff}.dark p{color:#d0e3da}.key{border-top:1px solid #45736c;padding:11px 0;font-weight:600;font-size:14px}
input{width:100%;accent-color:#1a7968;display:block;margin:14px 0 4px}output,label{font-weight:700}output{color:#096f60;font:700 19px monospace}
.ends{display:flex}#reading{display:grid;grid-template-columns:repeat(3,1fr);gap:8px;margin:16px 0}
#reading div{padding:12px;background:#f0f5f2;border-radius:4px}#reading b{font:600 16px monospace}
li{border-top:1px solid #e3eceb;padding:4px 0;font-size:14px}ul{padding:0;margin:12px 0}code,details{font-size:13px;overflow-wrap:anywhere;color:#365b5a}summary{cursor:pointer}
@media(max-width:925px){.layout{grid-template-columns:1fr}.wide{order:-2}.dark{order:-1}}
@media(max-width:560px){main{margin-top:10px}section{padding:14px}.line{flex-wrap:wrap}.item{grid-template-columns:1fr 72px 85px;gap:4px}.bar{grid-row:2;grid-column:1/-1}.pair{font-size:12px}.item>div{font-size:13px}#reading{grid-template-columns:1fr}#reading div{display:flex;align-items:center;justify-content:space-between}h3{font-size:22px}header{font-size:11px}}
</style><main><header><span>COPPERLOOP / DOCK</span>1.11.0</header>"""

FOOT = """
const slider=document.getElementById("current");
function read(){
 const current=Number(slider.value),count=Math.round(current/step);
 document.getElementById("amount").textContent=current+" mA";
 const values=[["取样压差",(current*ohm).toFixed(2)+" mV"],["16 位传输字","0x"+(count<<4).toString(16).toUpperCase().padStart(4,"0")],["换算读数",(count*step).toFixed(3)+" mA"]];
 document.getElementById("reading").replaceChildren(...values.map(([name,value])=>{
 const wrap=document.createElement("div"),a=document.createElement("small"),b=document.createElement("b");
 a.textContent=name;b.textContent=value;wrap.append(a,b);return wrap;}));
}
slider.oninput=read;read();
const buttons=Array.from(document.querySelectorAll("button"));
buttons.forEach(b=>b.onclick=()=>{
 buttons.forEach(t=>t.setAttribute("aria-pressed",String(b===t)));
 document.querySelectorAll("article").forEach(a=>a.hidden=a.id!==b.getAttribute("aria-controls"));
});
</script></main></html>"""
