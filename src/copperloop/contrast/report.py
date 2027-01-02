"""Single-file Chinese comparison of public self-tests and stratified native checks."""

import base64
import hashlib
import json
import re
from pathlib import Path

from ..extension import schema
from ..studio import probe

_ARMS = (
    "keep",
    "forced",
    "nominal_nearest",
    "full_nearest",
    "nominal",
    "no_short",
    "full",
)
_LAYERS = (
    "passing",
    "adjacent_missed",
    "adjacent_short",
    "adjacent_other",
    "far_short",
    "far_other",
)
_FAMILIES = ("single", "divider")
_CATALOGUES = (schema.RESISTORS, schema.CAPACITORS, schema.RESISTORS)


def _need(ok):
    if not ok:
        raise ValueError("inconsistent contrast evidence")


def _count(value):
    _need(type(value) is int and value >= 0)
    return value


def _mask(encoded, key):
    raw = encoded[key]
    _need(type(raw) is str and re.fullmatch(r"(?:[01][a-f0-9]{2}){9}", raw))
    return [int(raw[i : i + 3], 16) for i in range(0, 27, 3)]


def _options(key):
    labels = key.split("-")
    _need(len(labels) in (2, 3))
    for j, value in enumerate(labels):
        catalogue = _CATALOGUES[j]
        _need(value in catalogue)
        i = catalogue.index(value)
        for k in (i - 1, i + 1):
            if 0 <= k < len(catalogue):
                yield "-".join([*labels[:j], catalogue[k], *labels[j + 1 :]])


def _results(native, keys):
    observations = native["observations"]
    _need(keys == observations.keys())
    result = {}
    for key in sorted(keys):
        raw = observations[key]
        status = raw["status"]
        _need(status in {"pass", "electrical_failure", "physical_failure", "unresolved"})
        # No native paths, process diagnostics, CAD or unconstrained user fields.
        result[key] = dict(
            status=status,
            failed=_codes(raw.get("failed", [])),
            missing=_codes(raw.get("missing", [])),
            conflict=raw.get("issue") == "record_disagreement",
            mismatch=key in native["mismatches"],
        )
    return result


_ELECTRICAL = frozenset(
    {
        "ctrl_gain",
        "ctrl_t95_ms",
        "ctrl_ripple_mv_pp",
        "mon_gain",
        "mon_t95_ms",
        "mon_ripple_mv_pp",
        "mon_step_min_v",
        "mon_step_max_v",
        "fault_current_ma",
        "fault_ctrl_gain",
    }
)


def _codes(items):
    _need(type(items) is list and len(items) <= 16)
    return [v if type(v) is str and v in _ELECTRICAL else "unknown" for v in items]


def _pack(summary, allocation, encoded):
    totals = summary["totals"]
    native = summary["native"]
    _need(summary["analytical"] == allocation["grid"] and summary["strata"] == allocation["groups"])
    starts = allocation["selected"]
    groups = []
    cases = []
    used = set()
    population = {}
    for family in _FAMILIES:
        grid = summary["analytical"][family]
        stats = {k: _count(grid[k]) for k in ("clean", "total", "reachable", "nominal_misses")}
        for arm in _ARMS:
            stats[arm] = {
                k: _count(grid[arm + "/" + k]) for k in ("edit", "pass", "repair", "damage")
            }
            _need(
                stats[arm]["pass"] == stats["clean"] + stats[arm]["repair"] - stats[arm]["damage"]
            )
        population[family] = stats
        for layer in _LAYERS:
            group = allocation["groups"].get(family + "/" + layer)
            if group is None:
                continue
            picked = group["selected"]
            _need(0 < len(picked) <= _count(group["size"]))
            groups.append(dict(family=family, layer=layer, total=group["size"], n=len(picked)))
            for key in picked:
                options = list(_options(key))
                _need(key.count("-") == (1 if family == "single" else 2))
                targets = starts[key]
                _need(targets.keys() == set(_ARMS) and targets["keep"] == key)
                _need(set(targets.values()) <= {key, *options})
                used.update(targets.values())
                cases.append(
                    dict(
                        key=key,
                        family=family,
                        layer=layer,
                        moves={arm: targets[arm] for arm in _ARMS},
                        choices=[dict(key=k, clean=not any(_mask(encoded, k))) for k in options],
                    )
                )
        _need(sum(g["total"] for g in groups if g["family"] == family) == stats["total"])
    _need(
        len(cases) == len(starts) == totals["audit_starts"]
        and {d["key"] for d in cases} == starts.keys()
    )
    _need(totals["population"] == len(encoded) == sum(p["total"] for p in population.values()))
    _need(
        totals["policies"] == len(_ARMS) and totals["audit_assignments"] == len(starts) * len(_ARMS)
    )
    _need(
        totals["distinct_filesets"] == len(used)
        and totals["model_calls"] == 0
        and totals["development_projects"] == 1
        and totals["topologies"] == 2
    )
    _need(type(totals["identical"]) is bool and type(totals["matches_fixed_plan"]) is bool)
    plan = probe.standard()
    results = _results(native, used)
    for key, row in results.items():
        row["masks"] = _mask(encoded, key)
    return dict(
        preview=summary.get("preview") is True,
        identical=totals["identical"],
        fixed=totals["matches_fixed_plan"],
        arms=list(_ARMS),
        groups=groups,
        cases=cases,
        population=population,
        evidence=results,
        conditions=plan["conditions"],
        gates=list(plan["limits"]),
    )


def render(summary: dict, allocation: dict, encoded: dict, out: Path):
    """Write once. Show only the fields required to trace one-step changes."""
    try:
        payload = _pack(summary, allocation, encoded)
    except (KeyError, TypeError, AttributeError, IndexError) as exc:
        raise ValueError("invalid contrast archive") from exc
    data = json.dumps(payload, ensure_ascii=True, allow_nan=False, separators=(",", ":"))
    data = data.replace("<", r"\u003c").replace(">", r"\u003e").replace("&", r"\u0026")
    signature = base64.b64encode(hashlib.sha256(_JS.encode()).digest()).decode("ascii")
    banner = (
        '<div id="preview" class="notice">首轮模拟调试预览 · 仅使用第一轮记录，第二轮尚未核对。禁止用作正式结果。</div>'
        if payload["preview"]
        else '<div id="preview" hidden></div>'
    )
    page = (
        _HEAD.replace("@HASH@", signature)
        + _CSS
        + _BODY.replace("@PREVIEW@", banner)
        + data
        + "</script><script>"
        + _JS
        + "</script></body></html>"
    )
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("xb") as target:
        target.write(page.encode("utf-8"))


_HEAD = """<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-@HASH@'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'">
<meta name="viewport" content="width=device-width,initial-scale=1">
<title>CopperLoop · 一次改值的自检对照</title>
<style>"""

_CSS = """
*{box-sizing:border-box}
:root{--ink:#112f37;--muted:#526b72;--line:#d7e2e1;--bg:#f2f6f5;--teal:#076854;--teals:#e2f4eb;--blue:#235d97;--blues:#eaf2fc;--bad:#ac3d24;--amber:#89590c;--num:ui-monospace,"SFMono-Regular",Consolas,monospace}
body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.55 -apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif;-webkit-font-smoothing:antialiased}
h1,h2,h3,p{margin:0}h1{font-size:clamp(27px,2.4vw,37px);letter-spacing:-.04em;line-height:1.3}h2{font-size:19px;letter-spacing:-.02em}h3{font-size:16px}
body,select,button,table{font-variant-numeric:tabular-nums}
.wrap{width:min(1400px,94%);margin:auto}.row{display:flex;align-items:center;gap:12px}.between{justify-content:space-between}
header{background:white;border-bottom:1px solid var(--line)}header>.wrap{min-height:62px}
.mark{font-weight:720;font-size:21px;letter-spacing:-.6px;gap:9px}.mark svg{width:33px;height:33px}
.edition,.code{font:12px/1.6 var(--num)}.edition{color:var(--muted);padding-left:15px;border-left:1px solid var(--line);margin-left:5px}
.pill{border-radius:6px;background:#eff3f4;font-size:12px;font-weight:600;padding:4px 8px;display:inline-flex;align-items:center;gap:6px;white-space:nowrap}
.intro{margin:26px 0 20px;align-items:end;flex-wrap:wrap}.intro p{margin-top:6px}.sub,small,.note,footer{color:var(--muted)}
.controls{gap:10px;flex-wrap:wrap}.controls label{display:grid;gap:4px;font-size:12px;font-weight:550;color:var(--muted)}
button,select{font:inherit;cursor:pointer;background:white;color:var(--ink);border:1px solid #c6d7d8;border-radius:8px;max-width:100%}
select,button.action{padding:7px 11px;height:38px;font-size:14px}
select{padding-right:20px}.action:hover,select:hover{border-color:var(--teal);color:var(--teal)}
button:disabled{opacity:.5;cursor:default}
button:focus-visible,select:focus-visible,summary:focus-visible,.scroll:focus-visible{outline:3px solid #d48030;outline-offset:2px}
.box{border-radius:15px;border:1px solid var(--line);background:white;min-width:0;box-shadow:0 2px 4px #25342e04}
.glossary{margin:-4px 0 15px;color:var(--muted);font-size:13px}.glossary b{color:var(--ink)}
.panels{display:grid;grid-template-columns:minmax(0, .91fr) minmax(0,1.09fr);gap:18px}
.probe{--tone:var(--teal);--soft:var(--teals)}.audit{--tone:var(--blue);--soft:var(--blues)}
.band{padding:18px 20px 15px;background:linear-gradient(125deg,var(--soft),white 105%);border-radius:14px 14px 0 0}
.eyebrow{color:var(--tone);font-size:12px;font-weight:640;letter-spacing:.065em;margin-bottom:4px}
.big{font:650 30px/1.2 var(--num);color:var(--tone)}.band .qty{white-space:nowrap;font-size:12px;color:var(--tone)}
.band h2{display:inline}.band .sub{font-size:13px;margin-top:10px;min-height:41px}
.metrics{display:grid;grid-template-columns:repeat(3,1fr);gap:5px;padding:16px 20px}
.metrics div{display:grid;gap:4px}.metrics div+div{border-left:1px solid var(--line);padding-left:16px}
.metrics label,.small,small{font-size:12px}.metrics label{color:var(--muted)}.metrics b{font:620 21px/1.25 var(--num)}
.scroll{max-width:100%;overflow:auto;scrollbar-width:thin}
table{width:100%;border-spacing:0;white-space:nowrap;font-size:13px;line-height:1.5;text-align:right}
td,th{padding:10px 9px;border-bottom:1px solid #e7eded;font-weight:500}
th:first-child,td:first-child{padding-left:20px;text-align:left}
th:last-child,td:last-child{padding-right:20px}
thead th{color:var(--muted);font-size:12px;background:#f6f8f9;font-weight:540}
tbody tr{--row:white;background:var(--row)}tbody tr[data-arm=full]{--row:var(--soft)}
tbody tr.active{--row:#fff7e7}tbody tr.active th:first-child{box-shadow:inset 3px 0 #bf820e}
tbody td{font-family:var(--num)}td:last-child{font-weight:670}
th button{border:0;border-radius:4px;text-align:left;font:inherit;font-weight:600;background:none;padding:1px 0;color:inherit}
th button:hover{text-decoration:underline;text-underline-offset:3px;text-decoration-color:var(--tone)}
.plus{color:var(--teal)}.minus{color:var(--bad)}.uncertain{color:var(--amber)}
.good{color:var(--teal);background:var(--teals)}.bad{color:var(--bad);background:#fff0e9}.pending{color:var(--amber);background:#fff4dc}.info{color:var(--blue);background:var(--blues)}
.meter{display:inline-flex;position:relative;align-items:center;justify-content:flex-end;min-width:57px;gap:4px}
.meter i{position:relative;width:42px;height:5px;background:#dce6e5;border-radius:3px;overflow:hidden;display:inline-block}
.meter b{height:100%;background:var(--tone);display:block;border-radius:3px}
.note{padding:13px 20px;font-size:13px}
.compare{margin:16px 0;background:#153943;color:white;padding:17px 21px;border-radius:13px;display:flex;align-items:center;gap:18px;justify-content:space-between}
.compare .sub{color:#c7dada;font-size:12px}.compare select{margin:5px 0;padding:6px 12px;background:#254a55;color:white;border-color:#60808a;font-weight:580}
#paired{display:flex;gap:8px;flex-wrap:wrap;flex:1;justify-content:flex-end}
#paired div{padding:3px 14px;border-left:1px solid #45616a;display:flex;flex-direction:column-reverse;gap:3px}
#paired span{font-size:12px;color:#d6e7e9}#paired b{font:600 22px var(--num)}#paired div:first-child b{color:#93edcd}
.detail{margin-top:16px;--tone:var(--teal);--soft:#edf8f2}
.detailHead{padding:18px 21px;flex-wrap:wrap;gap:10px}
.pager{flex-wrap:wrap;gap:7px}.pager select{max-width:340px}
.focus{margin:0 20px 16px;display:grid;grid-template-columns:minmax(0,.8fr) minmax(0,1.3fr) minmax(0,1fr);align-items:center;gap:15px;padding:15px 17px;background:#f3f7f7;border-radius:10px}
.focus>div{min-width:0}.focus h3{font-size:15px}.focus .value{font:600 16px/1.55 var(--num);margin:3px 0}
#moves td{text-align:left;font-family:inherit;white-space:normal;min-width:90px;max-width:290px}
#moves thead th{text-align:left}#moves td:nth-child(3),#moves td:nth-child(4){font:13px/1.6 var(--num);white-space:nowrap}
#moves td:nth-child(5){white-space:nowrap}#moves td:last-child{font-weight:450}
#moves small{display:block;margin-top:2px}.muted{color:var(--muted)}
.nearby{padding:15px 21px}.chips{display:flex;gap:7px;flex-wrap:wrap;margin-top:10px}
.choice{padding:9px 12px;flex:1 1 163px;border:1px solid var(--line);border-radius:9px}.choice small{display:block;margin-top:5px}.choice strong{font:560 13px var(--num)}
details{border-top:1px solid var(--line);padding:0 21px}summary{font-weight:620;cursor:pointer;padding:13px 0}
.tiles{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:9px;margin-bottom:16px}
.tile{background:#f4f7f7;border-radius:8px;padding:10px 13px;display:grid;gap:3px;font-size:13px}
.tile b{font-weight:600}.tile .row{flex-wrap:wrap;gap:7px}
.method{padding:0 0 16px;line-height:1.8;max-width:105ch}.method p+p{margin-top:8px}
footer{margin:16px auto 35px;font-size:12px}.notice{background:#fff0c8;color:#79520e;padding:10px;text-align:center;font-weight:650;font-size:14px}
[hidden]{display:none!important}
@media(max-width:1220px){.panels{gap:12px}.meter i{display:none}.meter{min-width:auto}.panels th,.panels td{padding:10px 6px}.panels th:first-child{padding-left:14px}.panels td:last-child,.panels th:last-child{padding-right:14px}}
@media(max-width:1030px){.panels{grid-template-columns:minmax(0,1fr)}.band .sub{min-height:0}.meter i{display:inline-block;width:70px}.compare{align-items:start;flex-direction:column;gap:10px}#paired{justify-content:start;gap:0;width:100%}#paired div{flex:1;padding:1px 8px}.focus{grid-template-columns:1fr 1fr}.focus>div:nth-child(2){grid-row:2;grid-column:1/-1}.tiles{grid-template-columns:repeat(2,minmax(0,1fr))}}
@media(max-width:660px){.wrap{width:94%}.edition{display:none}.mark{font-size:18px}.mark svg{width:28px}.intro{margin-top:20px}
header>.wrap{min-height:55px}.controls{width:100%;display:grid;grid-template-columns:1fr 1fr;gap:8px}.controls label{min-width:0}.controls select{width:100%;font-size:13px;padding:6px 2px}.controls .action{height:30px;padding:1px 8px;grid-column:1/-1}
.band{padding:15px}.big{font-size:24px}h2{font-size:17px}.metrics{padding:14px}.metrics b{font-size:18px}.metrics div+div{padding-left:10px}.meter i{display:none}
.note{padding:12px 14px}.detailHead,.nearby,.compare{padding:15px}details{padding:0 15px}.focus{margin:0 14px 12px;padding:12px;grid-template-columns:1fr;gap:8px}.focus .value{font-size:14px}.tiles{grid-template-columns:1fr}
.scroll th:first-child{position:sticky;left:0;z-index:1;background:var(--row,#f6f8f9);border-right:1px solid var(--line);padding-left:12px}.scroll table{font-size:12px}
.pager{display:grid;width:100%;grid-template-columns:39px minmax(0,1fr) 39px}.pager select{width:100%;max-width:none;font-size:13px;padding:4px}
#paired{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:11px}.choice{flex-basis:133px}.pill{font-size:11px}}
@media print{body{background:white}.wrap{width:100%}.action,.meter i{display:none}.panels{display:block}.box{margin-bottom:10px;break-inside:avoid}.compare{background:white;color:var(--ink);border:1px solid var(--line)}
#paired span,#paired div b,.compare .sub,.compare select{color:var(--ink)!important}.scroll{overflow:visible}table,#moves td{font-size:10px}td,th{padding:4px}}
"""

_BODY = """
</style></head><body>
@PREVIEW@
<header><div class="wrap row between">
<div class="mark row"><svg viewBox="0 0 36 36" aria-hidden="true"><rect x="1" y="1" width="34" height="34" rx="10" fill="#16463e"/>
<path d="M24 10H13L8 15v6l5 5h11M19 10v7l4 4h5" fill="none" stroke="#b4f4cf" stroke-width="2.1" stroke-linecap="round"/>
<g fill="#fff1cf"><circle cx="24" cy="10" r="2.4"/><circle cx="28" cy="21" r="2.4"/><circle cx="24" cy="26" r="2.4"/></g></svg>
CopperLoop<span class="edition">SNS07 · v1.5.2</span></div>
<span class="pill" id="runstate"></span>
</div></header>
<main class="wrap">
<noscript>此报告使用内嵌 JavaScript 呈现离线表格，请在支持 JavaScript 的浏览器中打开。</noscript>
<div class="row between intro">
<div><h1>只改一档，自检能修复多少初稿？</h1>
<p class="sub">一块开发板，两种固定布局。七套规则各可修改一个元件值，最多移动一个目录档位。全程未调用模型。</p></div>
<div class="controls row" style="align-items:end">
<label>电路类型<select id="family"><option value="all">全部电路</option><option value="single">单极 RC</option><option value="divider">分压 RC</option></select></label>
<label>独立验收分层<select id="stratum"><option value="all">全部分层</option></select></label>
<button id="reset" class="action" type="button">重置筛选</button></div></div>

<p class="glossary" id="glossary"><b>标称最近</b>只检查标称工况，发现失败才选择相对变化最小的相邻档位。<b>去短路诊断</b>检查九组工况，但跳过短路电流和短路时的 CTRL 增益。</p>
<div class="panels">
<section class="box probe" aria-labelledby="population-title">
<div class="band"><div class="eyebrow">A　全部参数组合 · 公开电路模型</div>
<div class="row between"><h2 id="population-title">自测预测</h2><div class="qty"><span id="pTotal" class="big"></span> 组</div></div>
<p class="sub" id="pNote"></p></div>
<div class="metrics" id="pMetrics"></div>
<div class="scroll" tabindex="0" role="region" aria-label="自测预测策略表">
<table id="population" aria-label="全部参数的自测预测"><thead><tr><th>策略</th><th>改值</th><th>修复</th><th>退化</th><th>净增</th><th>终稿通过</th></tr></thead><tbody></tbody></table></div>
<p class="note" id="pDelta"></p>
</section>

<section class="box audit" aria-labelledby="native-title">
<div class="band"><div class="eyebrow">B　分层抽样 · KiCad 与 ngspice</div>
<div class="row between"><h2 id="native-title">独立验收</h2><div class="qty"><span class="big" id="nTotal"></span> 份初稿</div></div>
<p class="sub" id="coverage"></p></div>
<div class="metrics" id="nMetrics"></div>
<div class="scroll" tabindex="0" role="region" aria-label="独立验收策略表">
<table id="native" aria-label="分层样本独立验收"><thead><tr><th>策略</th><th>改值</th><th>修复</th><th>退化</th><th>保留</th><th>仍失败</th><th>未决</th><th>终稿通过</th></tr></thead><tbody></tbody></table></div>
<p class="note" id="nNote"></p>
</section>
</div>

<section class="compare" aria-label="同稿策略配对">
<div><h3>同稿配对 · 九组诊断对比</h3>
<select id="arm" aria-label="选择与九组诊断比较的策略"></select>
<p class="sub" id="cost"></p></div>
<div id="paired" aria-live="polite"></div>
</section>

<article class="box detail">
<div class="detailHead row between">
<div><div class="eyebrow">C　同一初稿的七种处理</div><h2>查看每次改值</h2></div>
<div class="pager row">
<button class="action" id="prev" type="button" aria-label="上一份初稿">←</button>
<select id="draft" aria-label="选择初稿"></select>
<button class="action" id="next" type="button" aria-label="下一份初稿">→</button>
</div></div>
<div class="focus" id="focus" aria-live="polite"></div>
<div class="scroll" tabindex="0" role="region" aria-label="七种策略的逐稿记录">
<table id="moves" aria-label="当前初稿的改值与独立验收"><thead><tr><th>策略</th><th>可见的自测问题</th><th>改动</th><th>终稿参数</th><th>状态变化</th><th>独立验收记录</th></tr></thead><tbody></tbody></table></div>
<div class="nearby"><h3>相邻一档有哪些选择？</h3><p id="nearNote" class="sub"></p><div class="chips" id="neighbors"></div></div>
<details id="diagnostics"><summary>原稿的九组自测工况</summary><div class="tiles" id="conditions"></div>
<p class="method sub">低档同时将新电阻、新电容乘以 0.99 和 0.80。高档同时乘以 1.01 和 1.20。原有器件保留标称值，表中阻值为源阻与仪表负载。</p></details>
<details id="strata"><summary>全部分层及抽样数量</summary><div class="tiles" id="layers"></div></details>
<details id="method"><summary>策略规则、分母与证据范围</summary><div class="method sub">
<p><b>全量表</b>按电路类型筛选，使用同一公开解析模型预测初稿与终稿。标称检查一组工况，九组检查八个端点与标称。去短路诊断仍看九组，但每组删去短路电流及短路时 CTRL 增益两项。初稿自测不通过且存在改一档就能通过的组合，才算一档可修。</p>
<p><b>独立验收表</b>额外接受分层筛选。先用初稿自测和全部相邻档划分六种情形，再按两种电路类型分别取样。每层采用预先固定的散列排序，少见情形被有意多抽。选中稿的通过比例不能外推到全部组合，更不能代表其他产品。</p>
<p><b>最近法</b>按新旧值变化的倍数选择最小改动。强制最近不看初稿是否通过。其余最近法只在本组自测发现失败后行动。诊断法按短路电流、短路时 CTRL 增益、原线增益、MON 增益、启动、纹波的顺序处理第一项适用问题。到达目录边界就保留原稿。</p>
<p><b>修复</b>是初稿失败而终稿通过，退化是初稿通过而终稿失败，保留指两次均通过。若任一端未决，该配对列入未决，终稿通过数仍按已知的终态统计。净增等于修复减退化。相同终稿只需一份独立验收证据，可被多个决策复用。</p>
<p><b>证据范围</b>仅为同一开发项目的规则消融，未执行盲测或模型实验。自测用于分析、编辑和分层，独立验收不回传给策略。审查记录来自已保存的 KiCad 工程与被动电路仿真，无法推断实物功能或生产适用性。</p>
</div></details>
</article>
<footer id="footer"></footer>
</main><script id="data" type="application/json">"""

_JS = r"""
"use strict";
const el=id=>document.getElementById(id), D=JSON.parse(el("data").textContent);
const F={single:"单极 RC",divider:"分压 RC"};
const G={passing:"初稿已通过",adjacent_missed:"可修 · 标称漏检",adjacent_short:"可修 · 涉及短路",adjacent_other:"可修 · 其他",
    far_short:"一档不可修 · 涉及短路",far_other:"一档不可修 · 其他"};
const A={keep:"不修改",forced:"强制最近",nominal_nearest:"标称最近",full_nearest:"九组最近",nominal:"标称诊断",no_short:"去短路诊断",full:"九组诊断"};
const HOW={keep:"保留原稿",forced:"不做自测，直接改一档",nominal_nearest:"标称失败后选最近档",full_nearest:"九组中出现失败后选最近档",nominal:"根据标称失败项选择改动",no_short:"九组诊断中屏蔽短路项",full:"根据九组全部失败项选择改动"};
const N={ctrl_gain:"CTRL 增益",ctrl_t95_ms:"CTRL 启动",ctrl_ripple_mv_pp:"CTRL 纹波",mon_gain:"MON 增益",
    mon_t95_ms:"MON 启动",mon_ripple_mv_pp:"MON 纹波",mon_step_v:"MON 电压范围",mon_step_max_v:"MON 电压上限",mon_step_min_v:"MON 电压下限",
    short_ctrl_gain:"短路时 CTRL 增益",fault_ctrl_gain:"短路时 CTRL 增益",short_ma:"短路电流",fault_current_ma:"短路电流"};
const STATUS={pass:"通过",electrical_failure:"电气失败",physical_failure:"物理失败",unresolved:"未决"};
const TRANS={repair:["修复","good"],damage:["退化","bad"],preserved:["保留通过","info"],still_failing:["仍失败","bad"],unresolved:["未决","pending"]};
const num=n=>n.toLocaleString("en-US"), sign=n=>(n>0?"+":"")+num(n);
const node=(tag,text,cls)=>{const x=document.createElement(tag);if(text!=null)x.textContent=text;if(cls)x.className=cls;return x;};
const set=(id,value)=>el(id).textContent=value;
const opt=(value,name)=>{let x=node("option",name);x.value=value;return x;};
const badge=(name,tone)=>node("span",name,"pill "+tone);
const pass=k=>D.evidence[k].status==="pass";
const unknown=k=>D.evidence[k].status==="unresolved";
const count=(list,test)=>list.filter(test).length;
const arms=D.arms, family=el("family"), layer=el("stratum"), arm=el("arm"), draft=el("draft");
const units=x=>x.slice(0,-1)+({k:" kΩ",M:" MΩ",n:" nF",u:" µF"})[x.slice(-1)];
const label=key=>key.split("-").map(units).join(" · ");
const statusTone=r=>r.status==="pass"?"good":r.status==="unresolved"?"pending":"bad";
const describe=names=>names.map(k=>N[k]||"其他检查").join("、");
const visible=(k,a)=>{
  if(a==="keep"||a==="forced")return "未自测";
  const masks=D.evidence[k].masks;
  const mask=(a.startsWith("nominal")?masks.slice(-1):masks).reduce((sum,x)=>sum|x,0);
  const names=D.gates.filter((name,i)=>(mask&(1<<i)) && !(a==="no_short"&&name.startsWith("short_")));
  if(a.endsWith("_nearest"))return names.length?"所检项失败":"所检项通过";
  return names.length?describe(names):"所检项通过";
};
function outcome(k,t){
  if(unknown(k)||unknown(t))return "unresolved";
  return pass(k)?(pass(t)?"preserved":"damage"):(pass(t)?"repair":"still_failing");
}
function change(k,t){
  if(k===t)return "未改值";
  const p=k.split("-"),q=t.split("-"),j=p.findIndex((x,i)=>x!==q[i]);
  return ["R101","C101","R102"][j]+"  "+units(p[j])+" → "+units(q[j]);
}
function facts(id,rows){
  el(id).replaceChildren(...rows.map(([name,n])=>{
    const item=node("div");item.append(node("label",name),node("b",num(n)));return item;
  }));
}
function startRow(a){
  const row=node("tr");row.dataset.arm=a;
  const th=node("th");th.scope="row";
  if(a==="full")th.append(node("b",A[a]));
  else{
    const btn=node("button",A[a]);btn.type="button";btn.title=HOW[a]+"，与九组诊断配对";
    btn.setAttribute("aria-pressed",String(a===arm.value));
    btn.onclick=()=>{arm.value=a;highlight();};th.append(btn);
  }
  row.append(th);return row;
}
function meter(n,total){
  const td=node("td"),cell=node("span",null,"meter"),line=node("i");
  const bar=node("b");bar.style.width=(total?100*n/total:0)+"%";
  line.append(bar);cell.append(line,node("span",num(n)));cell.title=num(n)+" / "+num(total);
  td.append(cell);return td;
}
const cell=(n,cls)=>node("td",num(n),n?cls:"");
let shown=[],stats={},native={};
function selectedFamilies(){
  return Object.keys(F).filter(k=>family.value==="all"||family.value===k);
}
function showPopulation(){
  const groups=selectedFamilies().map(k=>D.population[k]);
  const sum=fn=>groups.reduce((n,g)=>n+fn(g),0);
  const total=sum(g=>g.total),clean=sum(g=>g.clean),reach=sum(g=>g.reachable),miss=sum(g=>g.nominal_misses);
  set("pTotal",num(total));
  set("pNote","标称自测通过 "+num(clean+miss)+" 组，其中 "+num(miss)+" 组在其他工况下失败。这里仅按电路类型筛选。");
  facts("pMetrics",[["初稿通过",clean],["一档可修",reach],["一档不可修",total-clean-reach]]);
  const body=el("population").tBodies[0];body.replaceChildren();
  for(const a of arms){
    const s=stats[a]={};for(const k of ["edit","repair","damage","pass"])s[k]=sum(g=>g[a][k]);
    const row=startRow(a);
    row.append(cell(s.edit),cell(s.repair,"plus"),cell(s.damage,"minus"),node("td",sign(s.repair-s.damage)),meter(s.pass,total));
    body.append(row);
  }
  set("pDelta","九组诊断修复 "+num(stats.full.repair)+" / "+num(total-clean)+" 份失败初稿。可修上限为 "+num(reach)+" 份，由所有相邻值的自测结果确定。");
}
function showNative(){
  const n=shown.length,files=[...new Set(shown.flatMap(s=>Object.values(s.moves)))];
  const starts=count(shown,s=>pass(s.key)),unknowns=count(shown,s=>unknown(s.key));
  const reachable=count(shown,s=>s.layer.startsWith("adjacent"));
  const layers=D.groups.filter(g=>selectedFamilies().includes(g.family)&&(layer.value==="all"||layer.value===g.layer));
  const pop=layers.reduce((n,g)=>n+g.total,0);
  set("nTotal",num(n));
  set("coverage","从 "+num(pop)+" 组参数中分层抽取。"+num(n)+" 份初稿 × 7 种策略，共 "+num(n*7)+" 次处理，对应 "+num(files.length)+" 份不同交付，相同交付共享验收记录。");
  facts("nMetrics",[["初稿通过",starts],["自测一档可修",reachable],["初稿未决",unknowns]]);
  const body=el("native").tBodies[0];body.replaceChildren();
  for(const a of arms){
    const s=native[a]={repair:0,damage:0,preserved:0,still_failing:0,unresolved:0,edits:0,passed:0};
    for(const d of shown){
      const target=d.moves[a];
      s[outcome(d.key,target)]++;s.edits+=Number(d.key!==target);s.passed+=Number(pass(target));
    }
    const row=startRow(a);
    row.append(cell(s.edits),cell(s.repair,"plus"),cell(s.damage,"minus"),cell(s.preserved),cell(s.still_failing),
      cell(s.unresolved,"uncertain"),meter(s.passed,n));body.append(row);
  }
  const missing=count(files,k=>D.evidence[k].missing.length),mismatch=count(files,k=>D.evidence[k].mismatch);
  const failed=n-starts-unknowns;
  const repaired=failed?"九组诊断修复 "+num(native.full.repair)+" / "+num(failed)+" 份已判失败的初稿。":"本组没有已判失败的初稿。";
  set("nNote",repaired+num(missing)+" 份交付有缺测项，"+num(mismatch)+" 份自测与电气验收不一致。分层样本不宜外推。");
}
function highlight(){
  const a=arm.value;
  for(const row of document.querySelectorAll("[data-arm]")){
    const current=row.dataset.arm===a;row.classList.toggle("active",current);
    const button=row.querySelector("button");if(button)button.setAttribute("aria-pressed",String(current));
  }
  const pairs={repair:0,damage:0,preserved:0,still_failing:0,unresolved:0};
  for(const d of shown)pairs[outcome(d.moves[a],d.moves.full)]++;
  const compare=a.startsWith("nominal")?"1 组 × 9 项":a==="no_short"?"9 组 × 7 项":a==="full_nearest"?"9 组 × 9 项":"0 组";
  set("cost","每稿自测工况与项数　9 组 × 9 项 对 "+compare);
  el("paired").replaceChildren(...[
    ["九组诊断独有通过","repair"],[A[a]+"独有通过","damage"],["均通过","preserved"],
    ["均失败","still_failing"],["未决","unresolved"]
  ].map(([label,key])=>{const div=node("div");div.append(node("span",label),node("b",pairs[key]));return div;}));
}
function decision(key){
  const ev=D.evidence[key],box=node("td");
  const primary=ev.conflict?"两轮记录不一致":ev.failed.length?describe(ev.failed):STATUS[ev.status];
  box.append(node("span",primary,ev.status==="pass"?"plus":ev.status==="unresolved"?"uncertain":""));
  if(ev.missing.length)box.append(node("small","缺测 "+describe(ev.missing),"uncertain"));
  if(ev.mismatch)box.append(node("small","自测与电气验收不一致","minus"));
  return box;
}
function showDraft(){
  const index=shown.findIndex(s=>s.key===draft.value),d=shown[index],k=d.key,r=D.evidence[k];
  el("prev").disabled=index===0;el("next").disabled=index===shown.length-1;
  const first=node("div"),second=node("div"),third=node("div");
  first.append(node("small","分层 · "+(index+1)+" / "+shown.length),node("h3",F[d.family]+" · "+G[d.layer]));
  second.append(node("small",d.family==="single"?"上臂 R101  /  电容 C101":"上臂 R101  /  电容 C101  /  下臂 R102"),node("div",label(k),"value"));
  third.append(node("small","初稿判定"),node("div"));
  third.lastChild.append(badge("自测 "+(r.masks.some(Boolean)?"失败":"通过"),r.masks.some(Boolean)?"bad":"good"),
    document.createTextNode(" "),badge("验收 "+STATUS[r.status],statusTone(r)));
  el("focus").replaceChildren(first,second,third);
  const body=el("moves").tBodies[0];body.replaceChildren();
  for(const a of arms){
    const t=d.moves[a],row=startRow(a),state=TRANS[outcome(k,t)],result=node("td");
    result.append(badge(...state));
    row.append(node("td",visible(k,a)),node("td",change(k,t),t===k?"muted":""),node("td",label(t)),result,decision(t));
    body.append(row);
  }
  const n=count(d.choices,x=>x.clean);
  set("nearNote",d.choices.length+" 个相邻组合中有 "+n+" 个通过完整自测。此处为事后检查，编辑策略未预览相邻方案的评分。");
  el("neighbors").replaceChildren(...d.choices.map(x=>{
    const b=node("div",null,"choice"),ev=D.evidence[x.key];
    b.append(node("strong",change(k,x.key)),node("small","自测"+(x.clean?"通过":"失败")+" · "+(ev?"验收"+STATUS[ev.status]:"未单独验收"),x.clean?"plus":""));
    return b;
  }));
  el("conditions").replaceChildren(...D.conditions.map(([rs,load,p],i)=>{
    const mask=r.masks[i],tile=node("div",null,"tile");
    tile.append(node("b",rs+" Ω  ·  "+load+" MΩ  ·  "+({low:"低档",high:"高档",nominal:"标称"})[p]),
      node("span",mask?describe(D.gates.filter((g,j)=>mask&(1<<j))):"全部通过",mask?"minus":"plus"));
    return tile;
  }));
  highlight();
}
function refresh(){
  const selected=selectedFamilies();
  shown=D.cases.filter(x=>selected.includes(x.family)&&(layer.value==="all"||x.layer===layer.value));
  if(!shown.length){layer.value="all";return refresh();}
  const previous=draft.value;
  draft.replaceChildren(...shown.map((d,i)=>opt(d.key,(i+1)+" / "+shown.length+"　"+label(d.key))));
  draft.value=shown.some(d=>d.key===previous)?previous:(shown.find(d=>d.layer==="adjacent_missed")||shown[0]).key;
  showPopulation();showNative();showDraft();
}
for(const key of Object.keys(G))layer.append(opt(key,G[key]));
for(const key of arms)if(key!=="full")arm.append(opt(key,A[key]));
arm.value="nominal";
el("layers").replaceChildren(...D.groups.map(g=>{
  const tile=node("div",null,"tile");
  tile.append(node("b",F[g.family]+" · "+G[g.layer]),node("span",num(g.total)+" 组中抽取 "+g.n+" 份初稿"));
  return tile;
}));
family.onchange=refresh;layer.onchange=refresh;arm.onchange=highlight;draft.onchange=showDraft;
el("prev").onclick=()=>{if(draft.selectedIndex>0){draft.selectedIndex--;showDraft();}};
el("next").onclick=()=>{if(draft.selectedIndex<shown.length-1){draft.selectedIndex++;showDraft();}};
el("reset").onclick=()=>{family.value="all";layer.value="all";arm.value="nominal";draft.value="";refresh();};
el("preview").hidden=!D.preview;
const run=el("runstate");
run.textContent=D.preview?"首轮调试 · 非正式":!D.fixed?"与冻结方案不一致":D.identical?"两轮记录一致":"两轮记录存在差异";
run.classList.add(!D.preview&&D.fixed&&D.identical?"good":"pending");
set("footer","CopperLoop　·　SNS07 公开开发工单　·　"+(D.preview?"第一轮调试，未经复验":"离线记录复核")+"　·　无模型调用");
refresh();
"""
