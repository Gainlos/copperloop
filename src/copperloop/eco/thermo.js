// Extra view for the split fixture. All decisions and measurements come from the archive.
const fixtureView = data.cases.E14.view;
const sitesBar = document.createElement("div");
sitesBar.className = "spread";
sitesBar.style.marginTop = "12px";
sitesBar.innerHTML =
  '<div class="switch" aria-label="两图同步缩放"><button data-site="0">R1 局部</button>' +
  '<button data-site="1">R6 局部</button><button data-site="2">全部走线</button></div>' +
  "<small>灰色为邻件边界，虚线为原位，红色为夹具，斜纹为重叠区域</small>";
$("info").before(sitesBar);
let zoom = 0;
sitesBar.addEventListener("click", (event) => {
  const target = event.target.closest("[data-site]");
  if (!target) return;
  event.stopPropagation();
  zoom = Number(target.dataset.site);
  frame();
});
$("edition").textContent = "COPPERLOOP　/　V0.7.22";
document.querySelector("h1").textContent = "换到温控板，双侧碰撞规则还有效吗？";
document.title = "CopperLoop · E14 温控板迁移";
labels.translate = "重复碰撞后同步平移";
$("legend").textContent = arms.map((a) => labels[a]).join(" → ");
$("matrix").nextElementSibling.textContent =
  "每格为同一块板上的一组起点。数字表示提交次数，× 表示未通过。黄色为结果不同，蓝线为轴向探测。";
$("top").style.marginBottom = "15px";
$("table").querySelector("tbody td").textContent = labels.translate;
$("meta").textContent =
  "KiCad " +
  data.kicad +
  "　·　" +
  totals.n +
  " 组　·　" +
  arms.map((a) => totals[a].passed).join(" → ") +
  " 组通过";
const unique = new Set(
  data.cases.E14.rows.flatMap((r) => r.attempts.map((t) => JSON.stringify(t.proposal))),
);
const blocked = groups.flatMap((g) => g.translations).filter((t) => t.movers.length === 1);
$("summary").textContent +=
  " 两种策略共提交 " +
  arms.reduce((n, a) => n + totals[a].attempts, 0) +
  " 次，去重后有 " +
  unique.size +
  " 个方案。双侧规则共跳过 " +
  blocked.length +
  " 次单侧重复碰撞后的同步平移机会。";

function focusSites() {
  sitesBar
    .querySelectorAll("button")
    .forEach((b) => b.setAttribute("aria-pressed", String(Number(b.dataset.site) === zoom)));
  const group = groups[index],
    rows = pair(group);
  const events = group.translations;
  if (events.length) {
    const e = events.find((t) => t.submission === steps[1] + 1) || events[0];
    const contacts = e.hits.map((p) => p.join(" × ")).join("、");
    $("drift").textContent =
      "双侧规则 · 第 " +
      e.submission +
      " 次提交前　" +
      contacts +
      " 重复碰撞。" +
      (e.movers.length === 1
        ? "仅 " + e.movers[0] + " 受阻，跳过同步平移"
        : "两侧都受阻，允许同步平移") +
      " [" +
      e.offset.join(", ") +
      "] 格。本组共有 " +
      events.length +
      " 次平移机会。";
  }
  document.querySelectorAll("#info article").forEach((article, side) => {
    const svg = article.querySelector("svg");
    const trial = rows[side].attempts[steps[side]];
    if (!trial) return;
    const p = trial.proposal,
      unit = fixtureView.order.grid_mm;
    const [cx, cy] = zoom === 2 ? [0, 0] : fixtureView.order.start[zoom].slice(1, 3);
    if (zoom !== 2) svg.setAttribute("viewBox", [cx - 6, cy - 3.7, 12, 7.4].join(" "));
    const layer = svg.querySelector(":scope > rect");
    const tile = "grid-" + side;
    svg.querySelector("pattern").id = tile;
    layer.setAttribute("fill", "url(#" + tile + ")");
    const hatch = "overlap-" + side;
    svg
      .querySelector("defs")
      .insertAdjacentHTML(
        "beforeend",
        '<pattern id="' +
          hatch +
          '" width=".16" height=".16" patternTransform="rotate(45)" patternUnits="userSpaceOnUse"><rect width=".065" height=".16" fill="#ff9189"/></pattern>',
      );
    let under = "",
      over = "";
    for (const [ref, [x, y, u, v]] of Object.entries(data.courtyards)) {
      const labelX = Math.max(x + 0.15, Math.min(u - 0.55, cx - 1.6));
      const labelY = Math.max(y + 0.37, Math.min(v - 0.17, cy + 2.32));
      under +=
        '<rect x="' +
        x +
        '" y="' +
        y +
        '" width="' +
        (u - x) +
        '" height="' +
        (v - y) +
        '" fill="#405657" fill-opacity=".63" stroke="#9cb4b5" stroke-width=".03"/>';
      if (zoom !== 2) {
        const lx = Math.max(x + 0.18, Math.min(u - 0.66, labelX, cx + 5.2));
        const ly = Math.max(y + 0.37, Math.min(v - 0.14, labelY, cy + 3.48));
        under +=
          '<text x="' +
          lx +
          '" y="' +
          ly +
          '" font-size=".32" fill="#dae9e9">' +
          esc(ref) +
          "</text>";
      }
      fixtureView.bodies.forEach((body, i) => {
        const delta = i ? p.b : p.a;
        const [l, t, r, b] = body.map((n, j) => n + delta[j % 2] * unit);
        const a = Math.max(l, x),
          c = Math.max(t, y),
          width = Math.min(r, u) - a,
          height = Math.min(b, v) - c;
        if (width > 1e-7 && height > 1e-7)
          over +=
            '<rect class="overlap" x="' +
            a +
            '" y="' +
            c +
            '" width="' +
            width +
            '" height="' +
            height +
            '" fill="url(#' +
            hatch +
            ')" stroke="#ff9189" stroke-width=".035"/>';
      });
    }
    layer.insertAdjacentHTML("afterend", under);
    svg.insertAdjacentHTML("beforeend", over);
    const reply = rows[side].replies[steps[side]];
    if (reply.stage === "grade") {
      article.querySelector("p").textContent +=
        "　·　DRC 错误 " + reply.errors + "，断网 " + reply.opens;
    } else if (reply.problems?.pad_clearance) {
      const nets = [...new Set(reply.problems.pad_clearance.map((x) => x[2]))];
      article.querySelector("p").textContent += "　·　焊盘间距不足 " + nets.join("、");
    }
  });
}
