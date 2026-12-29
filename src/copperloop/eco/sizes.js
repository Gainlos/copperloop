// Match probe indices across fixture conditions. Each condition regenerates its own sites.
const transverse = arms.includes("transverse");
const rectangular = transverse || data.protocol === "eco-aspect-0.7.26";
const redirecting = arms.includes("redirect");
const caseKeys = Object.keys(data.cases);
const dimensions = Object.fromEntries(
  caseKeys.map((k) => [
    k,
    data.cases[k].view.order.slots.map(([x, y, right, bottom]) => {
      const w = (right - x).toFixed(1),
        h = (bottom - y).toFixed(1);
      return rectangular ? w + "×" + h : w;
    }),
  ]),
);
$("edition").textContent = "COPPERLOOP　/　V0.7.24";
document.title = "CopperLoop · E14 夹具尺寸对照";
document.querySelector("h1").textContent = "夹具变大后，同步平移还能解围吗？";
$("summary").textContent = $("summary").textContent.replace("按板去重", "按尺寸组合分别去重");
$("matrix").nextElementSibling.textContent =
  "每行是同一块温控板的不同夹具尺寸，单位为 mm。黄色表示结果不同，橙色为共同失败，蓝线为轴向探测。" +
  "点上方卡片切换尺寸，保留探测编号。实际探测位置随尺寸重新生成。";

if (rectangular) {
  $("edition").textContent = "COPPERLOOP　/　V0.7.26";
  document.title = "CopperLoop · 长方形夹具对照";
  document.querySelector("h1").textContent = "只改变一条边，等距转向还有效吗？";
  $("matrix").nextElementSibling.textContent =
    "以 R1 边长 0.4 mm、R6 边长 0.8 mm 的方形夹具为参照，每行只将其中一条边调整到 0.6 mm。尺寸为宽 × 高。黄色表示结果不同，橙色为共同失败。点击尺寸卡片保留探测编号。";
  $("summary").textContent +=
    " 末次等距转向共触发 " + groups.filter((g) => g.turn).length + " 次。";
  const preferred = groups.findIndex((g) => !g.redirect.passed && g.escapes.length);
  if (preferred >= 0) index = preferred;
  if (transverse) {
    $("edition").textContent = "COPPERLOOP　/　V0.7.27";
    document.title = "CopperLoop · 按夹具尺寸换轴";
    document.querySelector("h1").textContent = "换个方向，要移动几格才能避开夹具？";
    $("summary").textContent +=
      " 新增换轴规则触发 " + groups.filter((g) => g.axis_change).length + " 次。";
    $("matrix").nextElementSibling.textContent += " 本轮复用已测工单，卡片只统计新增换轴规则。";
  }
} else if (redirecting) {
  $("edition").textContent = "COPPERLOOP　/　V0.7.25";
  document.title = "CopperLoop · 末次换向验证";
  document.querySelector("h1").textContent = "碰撞转移到另一侧，最后一次该往哪走？";
  const rows = [];
  for (const [k, s] of Object.entries(data.stats.cohorts)) {
    if (!s.n) continue;
    rows.push(
      (k === "known" ? "已测" : "新增") +
        "尺寸　" +
        arms.map((a) => s[a].passed + "/" + s.n).join(" → ") +
        " 组通过",
    );
  }
  $("meta").textContent = rows.join("　·　");
  $("summary").textContent +=
    " 末次等距转向共触发 " + groups.filter((g) => g.turn).length + " 次。";
  $("summary").textContent += " KiCad " + data.kicad + "。";
}
const sizesStyle = document.createElement("style");
sizesStyle.textContent = `
  .expanded #top { grid-template-columns: repeat(auto-fit,minmax(max(22%,min(220px,100%)),1fr)) }
  #top button { padding: 15px; text-align: left; background: white; color: var(--ink);
    white-space: normal; border: 1px solid #c9dcd7; border-radius: 11px; }
  #top button[aria-pressed=true] { box-shadow: inset 0 3px #168367; border-color: #168367; background: #f1faf6 }
  #top button:hover { border-color: #168367 }
  #top button small { display:block; margin-top: 7px; line-height: 1.5; color: var(--sub) }
  #top em { color: var(--sub); font-size: 12px; font-style: normal; float: right; }
  #top button[data-fresh=true] em { color: #285898; font-weight: 600 }
  @media (max-width: 850px) {
    #top em { float: none; margin-left: 5px; font-size: 10px }
  }
  .matrix b { font-variant-numeric: tabular-nums; font-size: 14px }
  @media (max-width: 700px) {
    .expanded #top { grid-template-columns: repeat(2,minmax(0,1fr)) }
    #top button { padding: 10px 8px; font-size: 12px }
    #top button strong { font-size: 17px }
    #top button small { font-size: 11px }
  }`;
document.head.appendChild(sizesStyle);
$("top").innerHTML = caseKeys
  .map((key, i) => {
    const [a, b] = dimensions[key];
    const s = data.stats.boards[key];
    const events = groups
      .filter((g) => g.case === key)
      .flatMap((g) => {
        const moves = redirecting
          ? [transverse ? g.axis_change : g.turn].filter(Boolean)
          : g.escapes;
        return moves.map((e) => pair(g)[1].replies[e.submission - 1].passed);
      });
    const { slots, grid_mm: grid } = data.cases[key].view.order;
    // E14 variant slots all share the positive corner of the original courtyard.
    const travel = (axis) =>
      1 + Math.floor((Math.max(...slots.map((r) => r[axis + 2] - r[axis])) + 1e-9) / grid);
    const limits = rectangular
      ? "<br>单轴平移避开夹具至少左移 " + travel(0) + " 格或上移 " + travel(1) + " 格"
      : "";
    const badge = data.fresh ? "<em>" + (data.fresh.includes(key) ? "新增" : "已测") + "</em>" : "";
    return (
      '<button data-size="' +
      i +
      '"><b>R1 ' +
      a +
      (rectangular ? "<br>R6 " : "　/　R6 ") +
      b +
      " mm</b>" +
      badge +
      "<strong>" +
      arms.map((arm) => s[arm].passed + "<span> / " + s.n + "</span>").join(" → ") +
      "</strong><small>提交 " +
      arms.map((arm) => s[arm].attempts).join(" → ") +
      (transverse ? " 次<br>新增换轴 " : redirecting ? " 次<br>触发转向 " : " 次<br>触发平移 ") +
      events.length +
      " 次，当次通过 " +
      events.filter(Boolean).length +
      " 次" +
      limits +
      "</small></button>"
    );
  })
  .join("");
$("top").addEventListener("click", (event) => {
  const button = event.target.closest("[data-size]");
  if (!button) return;
  event.stopPropagation();
  const current = groups[index],
    key = caseKeys[+button.dataset.size];
  if (key === current.case) return;
  zoom = dimensions[key][0] === dimensions[current.case][0] ? 1 : 0;
  index = groups.findIndex((g) => g.case === key && g.index === current.index);
  show();
});
function showSizes() {
  const key = groups[index].case;
  const [a, b] = dimensions[key];
  const focus = $("focus");
  const suffix = "　·　R1 " + a + " / R6 " + b + " mm";
  if (!focus.textContent.endsWith(suffix)) focus.textContent += suffix;
  $("top")
    .querySelectorAll("[data-size]")
    .forEach((button, i) => {
      button.setAttribute("aria-pressed", String(key === caseKeys[i]));
      if (data.fresh) button.dataset.fresh = String(data.fresh.includes(caseKeys[i]));
    });
  $("matrix")
    .querySelectorAll(".matrix b")
    .forEach((heading, i) => {
      if (rectangular) {
        const dims = dimensions[caseKeys[i]];
        const j = dims.findIndex((d) => d.includes("0.6"));
        heading.textContent = (j ? "R6 " : "R1 ") + (dims[j].startsWith("0.6") ? "改宽" : "改高");
      } else heading.textContent = dimensions[caseKeys[i]].join(" / ") + " mm";
    });
}
