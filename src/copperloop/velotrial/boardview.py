"""Local, interactive comparison of two already verified VP-AUX development boards.

Uses KiCad 9 coordinates throughout, including in the reverse copper view.
No references to output paths, fonts, remote services or project assets.
"""

import base64
import hashlib
import json
import math

import sexpdata as sx

from ..hubeco.layout import children, get, refs, require
from ..veloboard import shadow

LAYERS = ("F.Cu", "B.Cu")


def _pair(node, key):
    x, y = get(node, key)[1:3]
    require(all(math.isfinite(v) for v in (x, y)), "non-finite coordinate")
    return x, y


def _shape(pad):
    w, h = _pair(pad, "size")
    shape = str(pad[3])
    require(shape in {"roundrect", "circle", "oval", "rect"} and w > 0 and h > 0, "pad shape")
    radius = {"rect": 0, "circle": 0.5, "oval": 0.5}.get(shape)
    if radius is None:
        radius = get(pad, "roundrect_rratio")[1]
    require(0 <= radius <= 0.5 and get(pad, "at")[3:] in ([], [0], [180]), "pad profile")
    drill = get(pad, "drill")[1] if children(pad, "drill") else 0
    require(0 <= drill < min(w, h), "drill")
    return [w, h, min(w, h) * radius, drill]


def _parts(board, items):
    packages = refs(board, "footprint")
    require(
        packages.keys() == items.keys() and len(packages) == len(children(board, "footprint")),
        "part population",
    )
    result = {}
    for ref, node in sorted(packages.items()):
        item = items[ref]
        x, y = _pair(node, "at")
        require(
            get(node, "layer")[1] == LAYERS[0]
            and get(node, "at")[3:] in ([], [0])
            and node[1] == item["footprint"],
            "package position",
        )
        pads = []
        for pad in children(node, "pad"):
            if not pad[1]:
                require(get(pad, "layers")[1:] in (["F.Mask"], ["F.Paste"]), "unassigned pad")
                continue
            dx, dy = _pair(pad, "at")
            pads.append([int(pad[1]), get(pad, "net")[2], x + dx, y + dy, *_shape(pad)])
        pads.sort()
        require(
            pads
            and [(n, net) for n, net, *_ in pads] == list(enumerate(item["nets"], 1))
            and len(item["pins"]) == len(pads),
            "pad mapping",
        )
        silk = []
        for line in children(node, "fp_line"):
            if get(line, "layer")[1] == "F.SilkS":
                a, b = _pair(line, "start")
                c, d = _pair(line, "end")
                silk.append([x + a, y + b, x + c, y + d])
        result[ref] = {k: item[k] for k in ("mpn", "value", "manufacturer", "pins", "footprint")}
        result[ref].update(pads=pads, silk=silk)
    return result


def _read(raw, items, metrics):
    board = sx.loads(raw.decode())
    require(metrics["projection"] == shadow.inspect(raw), "projection mismatch")
    outline = get(board, "gr_rect")
    bounds = [*_pair(outline, "start"), *_pair(outline, "end")]
    require(bounds[0] < bounds[2] and bounds[1] < bounds[3], "board size")
    parts = _parts(board, items)
    names = {r[1]: r[2] for r in children(board, "net")}
    tracks = [
        [
            names[get(s, "net")[1]],
            LAYERS.index(get(s, "layer")[1]),
            get(s, "width")[1],
            *_pair(s, "start"),
            *_pair(s, "end"),
        ]
        for s in children(board, "segment")
    ]
    vias = [
        [names[get(v, "net")[1]], *_pair(v, "at"), get(v, "size")[1], get(v, "drill")[1]]
        for v in children(board, "via")
    ]
    require(len(tracks) == metrics["segments"] and len(vias) == metrics["vias"], "routing mismatch")
    require(
        abs(math.fsum(math.hypot(x - u, y - v) for _, _, _, x, y, u, v in tracks) - metrics["mm"])
        < 1e-6,
        "length mismatch",
    )
    fill = [[], []]
    for zone in children(board, "zone"):
        require(names[get(zone, "net")[1]] == "GND", "ground fill")
        for polygon in children(zone, "filled_polygon"):
            points = children(get(polygon, "pts"), "xy")
            path = "M" + " ".join(f"{x},{y}" for _, x, y in points) + "Z"
            fill[LAYERS.index(get(polygon, "layer")[1])].append(path)
    require(all(fill), "unfilled")
    return bounds, parts, dict(tracks=tracks, vias=vias, fill=fill, metrics=metrics)


def _hash(source):
    return base64.b64encode(hashlib.sha256(source.encode()).digest()).decode()


def content(original: bytes, guarded: bytes, items: dict, metrics: dict) -> str:
    """Create an English offline explorer using saved boards and their audited measurements."""
    bounds, parts, left = _read(original, items, metrics["baseline"])
    right_bounds, right_parts, right = _read(guarded, items, metrics["guard"])
    require((bounds, parts) == (right_bounds, right_parts), "inconsistent placements")
    payload = dict(
        bounds=bounds, parts=parts, boards=dict(baseline=left, guard=right), watch=shadow.WATCH
    )
    data = json.dumps(
        payload, sort_keys=True, separators=(",", ":"), allow_nan=False, ensure_ascii=True
    )
    data = data.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    script = '"use strict";\nconst model=' + data + ";\n" + _SCRIPT
    csp = f"default-src 'none'; style-src 'sha256-{_hash(_STYLE)}'; script-src 'sha256-{_hash(script)}'; base-uri 'none'; form-action 'none'"
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{csp}">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>VP-AUX board explorer · CopperLoop</title>"
        f"<style>{_STYLE}</style></head><body>{_HTML}<script>{script}</script></body></html>"
    )


_HTML = """
<header>
 <div class="brand"><svg width="29" height="29" viewBox="0 0 32 32" fill="none" stroke="currentColor" stroke-width="2.8" aria-hidden="true"><path d="M26 9V4H11L4 11V28H20L27 21V15H15L11 19"/><circle cx="10" cy="20" r="2.3"/><circle cx="26" cy="10" r="2.3"/></svg>CopperLoop</div>
 <span><span class="wide">PCB EXPLORER &nbsp; / &nbsp; </span>VP-AUX</span>
</header>
<main>
 <section class="heading">
  <div><h1>Auxiliary light controller</h1><p id="spec"></p></div>
  <div class="switch" id="revision" role="group" aria-label="Routing variant">
   <button data-rev="baseline">Original</button><button data-rev="guard">Guarded</button>
  </div>
 </section>
 <div class="deck">
  <section class="plot">
   <div class="bar">
    <div class="switch" id="layers" role="group" aria-label="Copper layers">
     <button data-layer="2">Both</button><button data-layer="0">Top</button><button data-layer="1">Bottom</button>
    </div>
    <div class="zoom">
     <button id="less" aria-label="Zoom out">−</button><button id="fit" title="Fit board" aria-label="Fit board">Fit</button><button id="more" aria-label="Zoom in">+</button>
    </div>
   </div>
   <canvas id="board" aria-label="VP-AUX copper map. Drag to pan or use arrow keys. Select any connection using the inspector." tabindex="0"></canvas>
   <div class="keys">
    <span class="top">Top</span><span class="back">Bottom</span><span class="hot">Selection</span><span class="risk">Crossing</span>
    <output id="hover"></output>
   </div>
  </section>
  <aside>
   <div class="search">
    <label for="query">Inspect the board</label>
    <div><input id="query" type="search" placeholder="Ref, part number or net" autocomplete="off" aria-label="Search references, part numbers and nets" autocapitalize="characters"><button id="browse">All</button></div>
   </div>
   <div id="inspect" aria-live="polite"></div>
   <div id="results" hidden></div>
  </aside>
 </div>
 <section class="probes"><h2>Test points</h2><div id="points"></div></section>
 <section class="compare">
  <div><div class="eyebrow">ROUTING COMPARISON</div><h2>Ground beneath switching traces</h2>
   <p>The guarded route keeps other signals away from the underside of three switching traces. Select a net to see its projected path.</p>
   <p id="cost"></p>
  </div>
  <div class="summary">
   <div class="row head"><span>Gap · mm</span><span>Original</span><span>Guarded</span></div>
   <div id="comparison"></div>
  </div>
 </section>
 <footer>Measurements use the saved KiCad 9 ground fill opposite each trace centerline. Top orientation on both layers. Dashed gold lines on the bottom project selected top switching traces. Crossings mark projected intersections of different nets on opposite layers. The drawing omits nonconductive features and simplifies silk. Geometry alone cannot establish electrical performance or manufacturing readiness.</footer>
</main>
"""
_STYLE = """
:root{font:15px/1.45 -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif;color:#152f32;background:#f5f5f0;--ink:#152f32;--line:#d8ded9;--muted:#546a6b;--paper:#fff;--accent:#006959;--mono:ui-monospace,"SFMono-Regular",Consolas,monospace}
*{box-sizing:border-box}
body,h1,h2,p{margin:0}
button,input{font:inherit;color:inherit;min-width:0}
button{cursor:pointer;line-height:1.15;border:none;background:none;border-radius:6px;padding:9px 11px;font-weight:560}
button:hover{background:#e9f3ef;color:#005e51}
button:focus-visible,input:focus-visible,canvas:focus-visible{outline:3px solid #da8126;outline-offset:-2px}
button:disabled{cursor:default;opacity:.43}
header,main{max-width:1330px;margin:auto;padding:0 clamp(16px,4vw,58px)}
header,header .brand,.heading,.bar,.keys,.zoom,.probes,.search div,.heading .switch,.switch,.line,.subhead{display:flex;align-items:center}
header,.heading,.bar,.line,.subhead{justify-content:space-between;gap:12px}
header{padding-block:20px;border-bottom:1px solid var(--line)}
header .brand{font-size:19px;font-weight:720;letter-spacing:-.8px;gap:9px}
header svg{color:#00826c}
header span,.eyebrow{font:600 11px/1.3 var(--mono);letter-spacing:1.1px;color:var(--accent)}
.heading{margin:28px 0 22px;flex-wrap:wrap}
h1{font-size:clamp(28px,3.3vw,44px);font-weight:610;line-height:1.12;letter-spacing:-.05em}
.heading p{color:var(--muted);font-size:14px;margin-top:9px;font-variant-numeric:tabular-nums}
.switch{background:#e6e9e4;border-radius:9px;padding:4px;gap:2px;font-size:14px}
#revision button{padding:11px 19px}
.switch [aria-pressed=true]{background:var(--paper);box-shadow:0 1px 4px #1e403222;color:var(--accent)}
.deck{display:grid;grid-template-columns:minmax(0,1fr) minmax(276px,25%);gap:16px}
.plot,aside,.probes,.compare{border-radius:16px}
.plot{background:#0d2025;color:#c4d4d2;min-width:0;display:flex;flex-direction:column;justify-content:space-between;overflow:hidden}
.bar{padding:14px 17px 6px;gap:5px}
.bar .switch{background:#1d343b}
.bar button{font-size:13px;min-height:32px}
.bar button:hover{color:white;background:#345358}
.bar [aria-pressed=true]{color:#fff;background:#405d62}
.zoom{gap:2px}
.zoom button{font-size:19px;padding:6px 9px}
#fit{font-size:13px}
canvas{display:block;width:100%;aspect-ratio:1.606;touch-action:none;cursor:crosshair;background:radial-gradient(#93cdc221 1px,transparent 1px) center / 18px 18px;user-select:none}
.keys{padding:10px 20px 17px;gap:17px;font-size:12px;flex-wrap:wrap}
.keys span:before{content:"";display:inline-block;width:8px;height:8px;border-radius:2px;margin-right:6px;background:var(--mark)}
.top{--mark:#55c9ab}.back{--mark:#aa9eed}.hot{--mark:#ffce64}.risk{--mark:#ff735e}
#hover{margin-left:auto;color:#f3f6ef;font:12px var(--mono)}
aside,.probes,.compare{background:white;border:1px solid var(--line);min-width:0}
aside{display:flex;flex-direction:column}
.search{border-bottom:1px solid var(--line);padding:19px}
.search label{display:block;font-size:17px;letter-spacing:-.5px;font-weight:625;margin-bottom:13px}
.search div{border:1px solid #cfd9d6;border-radius:9px;overflow:hidden}
.search input{width:100%;font-size:14px;padding:11px 10px;border:0}
.search button{font-size:13px;color:var(--accent)}
#results,#inspect{padding:20px;min-height:0;overflow:auto;scrollbar-gutter:stable;flex:1 1 0;width:100%}
#inspect p,#results p{font-size:13px;color:var(--muted);margin-top:5px;overflow-wrap:anywhere}
#inspect h2{font:600 22px var(--mono);margin:12px 0 5px;overflow-wrap:anywhere}
.subhead button{padding:7px;color:var(--accent);font-size:12px;background:#ebf5f0}
#inspect .stats{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin:17px 0}
.stats span{font-size:12px;color:var(--muted);padding:10px;background:#f3f6f2;border-radius:8px}
.stats b{display:block;color:var(--ink);font:600 16px var(--mono);margin-top:4px}
.list{margin-top:14px}
.line{width:100%;border-top:1px solid #e8ebe6;border-radius:0;gap:9px;padding:11px 3px;text-align:left}
.line b{font:600 13px var(--mono);color:var(--accent);flex:none}
.line span{overflow-wrap:anywhere;font-weight:400;font-size:13px;color:var(--muted);text-align:right}
.probes{margin:15px 0 24px;padding:15px 20px;gap:15px}
.probes h2{font-size:15px;font-weight:600;white-space:nowrap}
#points{display:grid;grid-template-columns:repeat(6,minmax(0,1fr));gap:6px;flex:1}
#points button{font:600 12px var(--mono);display:flex;gap:7px;background:#f2f5f1;justify-content:center;padding:10px 6px}
#points b{font-weight:450;color:var(--muted)}
#points button:hover,#points [aria-pressed=true]{background:#d9f2e7;color:var(--accent)}
.compare{padding:clamp(18px,3vw,36px);display:grid;grid-template-columns:1fr 1.2fr;gap:6%}
.compare h2{font-weight:600;letter-spacing:-.04em;line-height:1.15;font-size:clamp(22px,2.3vw,31px);margin-top:10px}
.compare p{margin-top:14px;font-size:14px;color:var(--muted);max-width:49ch}
.row{display:grid;grid-template-columns:1fr 1fr 1fr;gap:6px;padding:10px 8px;width:100%;font:14px var(--mono);text-align:right;align-items:center}
.row span:first-child{text-align:left;font-weight:600}
.row.head{font:13px -apple-system,BlinkMacSystemFont,"Segoe UI",Arial,sans-serif;color:var(--muted);border-bottom:1px solid var(--line)}
button.row span:first-child{color:var(--accent);text-decoration:underline;text-underline-offset:3px}
.row[aria-pressed=true]{background:#e8f4ee}
.total{font-weight:600;border-top:1px solid var(--line)}
footer{font-size:13px;line-height:1.65;color:var(--muted);margin:24px 2px 38px;max-width:97ch}
@media(max-width:960px){.deck{grid-template-columns:minmax(0,1fr) 256px}.keys{gap:10px}#hover{width:100%;text-align:left}#points button{flex-direction:column}#inspect,#results,.search{padding:14px}.compare{gap:23px}}
@media(max-width:780px){
header{padding-block:15px}header span{font-size:10px;letter-spacing:.6px}
.heading{margin:20px 0 15px}.deck{display:flex;flex-direction:column;gap:12px}
#inspect,#results{flex:none;max-height:300px;padding:15px 18px}
.search{display:flex;gap:10px;align-items:center;padding:12px 16px}
.search label{margin:0;white-space:nowrap;font-size:15px}.search div{flex:1}.search input{font-size:16px}
.probes{align-items:stretch;flex-direction:column;gap:9px;padding:15px}
#points{grid-template-columns:repeat(3,1fr)}#points button{flex-direction:row;flex-wrap:wrap;font-size:12px}
.compare{grid-template-columns:minmax(0,1fr)}#hover{display:none}
.keys{justify-content:space-between;padding:9px 15px 13px;gap:4px;font-size:11px}
.bar{padding:10px 11px}.bar button{font-size:12px;padding:7px 8px}.zoom button{font-size:18px}
#revision button{padding:9px 14px}.heading p{font-size:13px}
}
@media(max-width:425px){
header .brand{font-size:17px}header .wide{display:none}
main{padding-inline:10px}.heading{padding-inline:5px}
.search{display:block}.search label{display:none}
#points button{gap:4px}.bar button{padding-inline:6px}.keys{font-size:10px;padding-inline:10px}
.keys span:before{margin-right:4px}.row{font-size:13px}.heading p{font-size:12px}
}
@media(prefers-reduced-motion:no-preference){button{transition:background-color .12s}}
"""
_SCRIPT = r"""
const $ = id => document.getElementById(id);
const {boards, parts, bounds, watch} = model;
const [x0, y0, x1, y1] = bounds, w = x1 - x0, h = y1 - y0;
const canvas = $("board"), ctx = canvas.getContext("2d");
const refs = Object.keys(parts).sort((a,b) => a.localeCompare(b, "en", {numeric:true}));
const nets = [...new Set(refs.flatMap(r => parts[r].pads.map(p => p[1])))].sort();
const ports = {J1:"BAT", J2:"AUX", J3:"LEVER", J4:"LAMP"};
const roles = {SW:"Buck switch",SWL:"Lamp switch",BST:"Bootstrap drive",
  VIN:"Protected input",V12:"12 V rail",V5:"5 V rail",LEVER:"Lever sense",
  I_LED:"Lamp current sense",GND:"Ground",PG:"Power good",RAW:"Input stage"};
for (const b of Object.values(boards))
  b.paths = b.fill.map(side => side.map(s => new Path2D(s)));
const center = pts => [
  (Math.min(...pts.map(p => p[0])) + Math.max(...pts.map(p => p[0]))) / 2,
  (Math.min(...pts.map(p => p[1])) + Math.max(...pts.map(p => p[1]))) / 2
];
for (const p of Object.values(parts)) p.center = center(p.pads.map(pin => pin.slice(2,4)));

let arm = "guard", layer = 2, ref = "", net = "SWL", zoom = 1;
let cx = (x0+x1)/2, cy = (y0+y1)/2, scale = 1, width = 1, height = 1;
let origin = null, hits = [], pending = false, browsing = false;
function fit() { zoom=1; cx=(x0+x1)/2; cy=(y0+y1)/2; redraw(); }
function clamp() {
  cx = Math.min(x1-w/2/zoom, Math.max(x0+w/2/zoom, cx));
  cy = Math.min(y1-h/2/zoom, Math.max(y0+h/2/zoom, cy));
}
function magnify(f) { zoom=Math.min(8,Math.max(1,zoom*f)); clamp(); redraw(); }
function focusSelection() {
  const all = ref ? [ref] : refs;
  const pts = all.flatMap(r=>parts[r].pads.filter(p=>ref||p[1]===net).map(p=>p.slice(2,4)));
  if (!ref) for (const b of Object.values(boards)) for(const [n,,,x,y,a,d] of b.tracks)
    if(n===net) pts.push([x,y],[a,d]);
  if(!pts.length) return fit();
  [cx,cy] = center(pts);
  const dx=Math.max(...pts.map(p=>Math.abs(p[0]-cx))), dy=Math.max(...pts.map(p=>Math.abs(p[1]-cy)));
  zoom=Math.max(1,Math.min(6,w/(2*dx+11),h/(2*dy+11)));
  clamp(); redraw();
}
const selected = n => ref ? parts[ref].pads.some(p=>p[1]===n) : n===net;
function stroke(x,y,u,v,color,size) {
  ctx.strokeStyle=color;ctx.lineWidth=size;ctx.beginPath();ctx.moveTo(x,y);ctx.lineTo(u,v);ctx.stroke();
}
function dot(x,y,r,color) {
  ctx.fillStyle=color;ctx.beginPath();ctx.arc(x,y,r,0,Math.PI*2);ctx.fill();
}
function box(x,y,a,b,r,color) {
  ctx.beginPath();ctx.roundRect(x,y,a,b,r);ctx.fillStyle=color;ctx.fill();
}
function tag(text,x,y,size,color,bg) {
  ctx.font="600 "+size+"px ui-monospace,Menlo,monospace";
  const a=ctx.measureText(text).width+.53;
  box(x-a/2,y-size*.64,a,size*1.28,.22,bg);
  ctx.fillStyle=color;ctx.textAlign="center";ctx.textBaseline="middle";ctx.fillText(text,x,y+.05);
}
function redraw() {
  $("hover").textContent=hint();
  if (pending) return;
  pending=true;
  requestAnimationFrame(()=>{pending=false;paint();});
}
function paint() {
  const b=boards[arm], ratio=Math.min(3,window.devicePixelRatio||1);
  width=canvas.clientWidth; height=canvas.clientHeight;
  canvas.width=Math.round(width*ratio);canvas.height=Math.round(height*ratio);
  if(width===0 || height===0) return;
  scale=Math.min(width/(w+5),height/(h+4))*zoom;
  ctx.scale(ratio,ratio);ctx.translate(width/2,height/2);
  ctx.scale(scale,scale);ctx.translate(-cx,-cy);ctx.lineCap="round";ctx.lineJoin="round";
  ctx.fillStyle="#142b30";ctx.fillRect(x0,y0,w,h);
  ctx.strokeStyle="#77978f";ctx.lineWidth=.13;ctx.strokeRect(x0,y0,w,h);
  const face=layer===1 ? 1 : 0;
  ctx.fillStyle=net==="GND"?"#6c6040":face?"#303758":"#165047";
  for (const path of b.paths[face]) ctx.fill(path,"evenodd");
  hits=[];
  const all=b.tracks.filter(t=>layer===2||t[1]===layer);
  const paths=all.sort((a,b)=>Number(selected(a[0]))-Number(selected(b[0]))||b[1]-a[1]);
  for (const [n,l,size,x,y,u,v] of paths) {
    const hot=selected(n);
    if(hot) stroke(x,y,u,v,"#162628",size+.33);
    stroke(x,y,u,v,hot?"#ffcf56":l?"#b1a2f2":"#57c9ad", Math.max(size,1/scale));
    hits.push({x,y,u,v,net:n,d:size/2});
  }
  if(layer===1 && watch.includes(net)) {
    ctx.save();
    ctx.setLineDash([.5,.34]);
    for(const [n,l,size,x,y,u,v] of b.tracks)
      if(l===0 && n===net) stroke(x,y,u,v,"#ffdc80",Math.max(.17,1.4/scale));
    ctx.restore();
  }
  if(layer!==1) for (const p of Object.values(parts))
    for(const l of p.silk) stroke(...l,"#b4dcc8",.085);
  for(const [n,x,y,size,hole] of b.vias) {
    dot(x,y,size/2,selected(n)?"#ffd466":"#d1bd8d"); dot(x,y,hole/2,"#0b191e");
    hits.push({x,y,u:x,v:y,net:n,d:size/2});
  }
  for(const r of refs) {
    const p=parts[r];
    for (const [no,n,x,y,a,d,rad,hole] of p.pads) {
      if(layer===1&&!hole) continue;
      const hot=r===ref||n===net;
      if(hot) {
        box(x-a/2-.22,y-d/2-.22,a+.44,d+.44,rad+.22,"#f8be39");
        box(x-a/2-.09,y-d/2-.09,a+.18,d+.18,rad+.09,"#0b2225");
      }
      box(x-a/2,y-d/2,a,d,rad,hot?"#ffdf78":"#dca476");
      if (hole) dot(x,y,hole/2,"#09171b");
      hits.push({x,y,u:x,v:y,net:n,ref:r,no,d:Math.min(a,d)/2,rx:a/2,ry:d/2});
    }
  }
  for (const r of refs) {
    const p=parts[r], [x,y]=p.center, hot=r===ref||p.pads.some(t=>t[1]===net);
    if(layer===1 && !p.pads.some(t=>t[7]) && !hot) continue;
    const tp=r.startsWith("TP"), conn=!!ports[r], big=/^[ULQJ]/.test(r);
    if(!hot&&!conn&&!tp&&scale<(big?4.7:10.3)) continue;
    if(!(r===ref||hot||scale>=5||conn)) continue;
    let label=conn ? r+" "+ports[r] : r;
    const size=Math.max(.79,Math.min(1.5,9.5/scale));
    const yy=conn?y-3.1:tp?y+(r==="TP6"? -2:1.95):y;
    tag(label,x,yy,size,hot?"#252e29":tp?"#dfeee1":"#ecf8f4",hot?"#ffce65":"#102c2d");
    hits.push({x,y:yy,u:x,v:yy,ref:r,d:.55*size,rx:label.length*size*.31,ry:size*.59});
  }
  for(const [n,row] of Object.entries(b.metrics.projection)) {
    for (const [other,pts] of Object.entries(row.crossings)) for (const [x,y] of pts) {
      const radius=Math.max(.59,4/scale);
      dot(x,y,radius+.13,"#2d2020"); dot(x,y,radius,"#ff735e");
      stroke(x-radius*.5,y-radius*.5,x+radius*.5,y+radius*.5,"#311d18",radius*.26);
      stroke(x-radius*.5,y+radius*.5,x+radius*.5,y-radius*.5,"#311d18",radius*.26);
      hits.push({x,y,u:x,v:y,d:radius,net:n,other});
    }
  }
  $("less").disabled=zoom<=1;$("more").disabled=zoom>=8;
}
function hit(e) {
  const rect=canvas.getBoundingClientRect();
  const x=(e.clientX-rect.left-width/2)/scale+cx, y=(e.clientY-rect.top-height/2)/scale+cy;
  let best=null, dist=5/scale;
  for(const t of hits) {
    const u=t.u-t.x,v=t.v-t.y;
    const f=Math.max(0,Math.min(1,((x-t.x)*u+(y-t.y)*v)/(u*u+v*v||1)));
    const d=t.rx ? Math.max(0,Math.abs(x-t.x)-t.rx,Math.abs(y-t.y)-t.ry) :
      Math.max(0,Math.hypot(x-t.x-f*u,y-t.y-f*v)-t.d);
    if(d<=dist) {dist=d;best=t;}
  }
  return best;
}
const hint=()=>zoom.toFixed(1)+"×  ·  Drag to pan";
canvas.onpointerdown=e=>{
  if(origin) return;
  canvas.setPointerCapture(e.pointerId);origin={x:e.clientX,y:e.clientY,cx,cy,id:e.pointerId,moved:false};
};
canvas.onpointermove=e=>{
  if(origin) {
    if(e.pointerId!==origin.id) return;
    const dx=e.clientX-origin.x,dy=e.clientY-origin.y;
    if(Math.hypot(dx,dy)>4) origin.moved=true;
    if(origin.moved) {cx=origin.cx-dx/scale;cy=origin.cy-dy/scale;clamp();redraw();}
    return;
  }
  const t=hit(e);
  $("hover").textContent=t?[t.ref,t.net,t.other].filter(Boolean).join(" · "):hint();
};
canvas.onpointerleave=()=>$("hover").textContent=hint();
canvas.onpointerup=e=>{
  if(origin?.id!==e.pointerId)return;
  const clicked=!origin.moved;origin=null;
  if(!clicked)return;
  const t=hit(e);
  if(t) select(t.ref||"",t.ref?"":t.net);
};
canvas.onlostpointercapture=e=>{if(origin?.id===e.pointerId) origin=null;};
canvas.onkeydown=e=>{
  const d={ArrowUp:[0,-1],ArrowDown:[0,1],ArrowRight:[1,0],ArrowLeft:[-1,0]}[e.key];
  if(d){e.preventDefault();cx+=d[0]*6/zoom;cy+=d[1]*6/zoom;clamp();redraw();}
  if(e.key==="+"||e.key==="=") magnify(1.5);
  if(e.key==="-") magnify(1/1.5);
  if(e.key==="0") fit();
};
function node(root,tag,text,css) {
  const e=document.createElement(tag);
  if(text!==undefined)e.textContent=text;
  if(css)e.className=css;root.append(e);return e;
}
function action(root,name,detail,r,n) {
  const btn=node(root,"button","","line");
  node(btn,"b",name);node(btn,"span",detail);
  btn.onclick=()=>{
    select(r,n,true);
    if(window.matchMedia("(max-width:780px)").matches)canvas.scrollIntoView({block:"nearest"});
  };
  return btn;
}
const pressed=(el,b)=>el.setAttribute("aria-pressed",String(b));
function select(r,n,focus=false) {
  ref=r; net=n; browsing=false; $("query").value="";
  if(focus) {
    if(layer!==2) {
      const visible=r ? parts[r].pads.some(t=>layer===0||t[7]) :
        boards[arm].tracks.some(t=>t[0]===n&&t[1]===layer);
      if(!visible && !(layer===1 && watch.includes(n))) layer=2;
    }
    focusSelection();
  }
  update();
}
function search() {
  const q=$("query").value.trim().toUpperCase();
  const visible=browsing||!!q;
  $("results").hidden=!visible;$("inspect").hidden=visible;
  $("browse").textContent=visible?"Close":"All";
  if(!visible)return;
  const results=$("results");
  results.replaceChildren();results.scrollTop=0;
  const matches=[];
  for(const r of refs) {
    const p=parts[r];
    if([r,p.mpn,p.manufacturer,p.value].some(s=>s.toUpperCase().includes(q)))
      matches.push([r,p.mpn==="DNP"?"Probe · "+p.value:p.mpn,r,""]);
  }
  for(const n of nets) if(n.toUpperCase().includes(q))matches.push([n,"Net","",n]);
  matches.sort((a,b)=>Number(b[0]===q)-Number(a[0]===q));
  node(results,"div",matches.length+" matches","eyebrow");
  if(!matches.length) node(results,"p","Try SWL, U2 or TP1.");
  for(const line of matches)action(results,...line);
}
function inspect() {
  const b=boards[arm], panel=$("inspect");
  panel.replaceChildren();panel.scrollTop=0;
  const bar=node(panel,"div","","subhead");
  const probe=ref.startsWith("TP");
  node(bar,"span",probe?"PROBE":ref?"COMPONENT":"NET","eyebrow");
  node(bar,"button","Locate").onclick=()=>{
    select(ref,net,true);
    canvas.scrollIntoView({block:"nearest"});
  };
  node(panel,"h2",ref||net);
  if(ref) {
    const p=parts[ref];
    node(panel,"p",probe?roles[p.value]||p.value:p.manufacturer);
    if(!probe)node(panel,"p",p.mpn+(p.value!==p.mpn?" · "+p.value:""));
    node(panel,"p",p.footprint.split(":").pop());
    if(layer===1&&!p.pads.some(t=>t[7]))node(panel,"p","Mounted on top. Select Locate to reveal its pads.");
    const list=node(panel,"div","","list");
    for(const [no,n] of p.pads) action(list,n,"Pin "+no+" · "+p.pins[no-1],"",n);
  } else {
    const tracks=b.tracks.filter(t=>t[0]===net);
    const length=tracks.reduce((s,[,,,x,y,u,v])=>s+Math.hypot(x-u,y-v),0);
    const vias=b.vias.filter(t=>t[0]===net).length;
    const attached=refs.filter(r=>parts[r].pads.some(p=>p[1]===net));
    node(panel,"p",(roles[net]||"Signal")+" · "+attached.length+" connected parts");
    const stats=node(panel,"div","","stats");
    node(node(stats,"span","Trace · mm"),"b",length.toFixed(2));
    node(node(stats,"span","Vias"),"b",vias);
    const projection=b.metrics.projection[net];
    if(projection) {
      node(node(stats,"span","Gap · mm"),"b",projection.gap_mm.toFixed(3));
      node(node(stats,"span","Crossings"),"b",Object.values(projection.crossings).flat().length);
    }
    if(layer===1 && projection) node(panel,"p","Dashed gold shows the top trace projected onto the bottom. Labels mark connected parts.");
    else if(layer!==2&&!tracks.some(t=>t[1]===layer)) node(panel,"p","No trace segments on this layer. Totals cover both layers.");
    if(projection) for(const [n,pts] of Object.entries(projection.crossings))
      action(panel,n,pts.length+" crossing"+(pts.length===1?"":"s"),"",n);
    const list=node(panel,"div","","list");
    for (const r of attached) action(list,r,parts[r].value,r,"");
  }
}
function update() {
  document.querySelectorAll("[data-rev]").forEach(b=>pressed(b,b.dataset.rev===arm));
  document.querySelectorAll("[data-layer]").forEach(b=>pressed(b,+b.dataset.layer===layer));
  document.querySelectorAll("[data-point]").forEach(b=>pressed(b,b.dataset.point===ref||parts[b.dataset.point].pads[0][1]===net));
  document.querySelectorAll("[data-watch]").forEach(b=>pressed(b,b.dataset.watch===net));
  inspect();search();redraw();
}
function init() {
  $("spec").textContent=w+" × "+h+" mm  ·  2 layers  ·  "+refs.length+" parts  ·  "+nets.length+" nets";
  for(const r of refs.filter(r=>r.startsWith("TP"))) {
    const n=parts[r].pads[0][1],btn=node($("points"),"button");
    node(btn,"b",r);node(btn,"span",n);btn.dataset.point=r;
    btn.onclick=()=>{select("",n,true);canvas.scrollIntoView({block:"nearest"});};
  }
  const a=boards.baseline.metrics,b=boards.guard.metrics;
  $("cost").textContent="Original to guarded · "+a.vias+" → "+b.vias+" vias and "+
    a.mm.toFixed(3)+" → "+b.mm.toFixed(3)+" mm of total trace length.";
  const total=metric=>watch.reduce((s,k)=>s+metric.projection[k].gap_mm,0);
  for(const n of [...watch,"Total"]) {
    const sum=n==="Total";
    const row=node($("comparison"),sum?"div":"button","",sum?"row total":"row");
    node(row,"span",n);
    for(const m of [a,b]) node(row,"span",(sum?total(m):m.projection[n].gap_mm).toFixed(3));
    if(!sum) {
      row.dataset.watch=n;
      row.onclick=()=>{select("",n,true);canvas.scrollIntoView({block:"nearest"});};
    }
  }
  document.querySelectorAll("[data-rev]").forEach(b=>b.onclick=()=>{arm=b.dataset.rev;update();});
  document.querySelectorAll("[data-layer]").forEach(b=>b.onclick=()=>{layer=+b.dataset.layer;update();});
  $("less").onclick=()=>magnify(1/1.6);$("more").onclick=()=>magnify(1.6);$("fit").onclick=fit;
  $("query").oninput=()=>{browsing=false;search();};
  $("query").onkeydown=e=>{
    if(e.key==="Escape"){browsing=false;$("query").value="";search();}
    if(e.key==="Enter"&&!$("results").hidden)$("results").querySelector("button")?.click();
  };
  $("browse").onclick=()=>{browsing=$("results").hidden;$("query").value="";search();};
  new ResizeObserver(redraw).observe(canvas);
  update();
}
init();
"""
