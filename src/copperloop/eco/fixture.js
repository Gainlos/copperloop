// Display neighbours only after the paired solver records have been audited.
const persistence = arms.includes("persistence") || arms.includes("transverse");
const sitesBar = document.createElement("div");
sitesBar.className = "spread";
sitesBar.style.marginTop = "12px";
sitesBar.innerHTML =
  '<div class="switch" aria-label="两图同步缩放"><button data-site="0"></button>' +
  '<button data-site="1"></button><button data-site="2">全部走线</button></div>' +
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
$("edition").textContent = "COPPERLOOP　/　" + (persistence ? "V0.7.23" : "V0.7.22");
document.querySelector("h1").textContent = persistence
  ? "换位后仍然碰撞，何时可以同步平移？"
  : "换到温控板，双侧碰撞规则还有效吗？";
document.title = "CopperLoop · " + (persistence ? "持续碰撞恢复" : "E14 温控板迁移");
labels.translate = "重复碰撞后同步平移";
labels.persistence = "连续两次受阻后恢复";
labels.redirect = "最后一次等距转向";
labels.transverse = "按夹具尺寸调整步数";
$("legend").textContent = arms.map((a) => labels[a]).join(" → ");
$("matrix").nextElementSibling.textContent =
  (persistence ? "每行对应一块开发板。" : "每格为同一块板上的一组起点。") +
  "数字表示提交次数，× 表示未通过。黄色为结果不同，蓝线为轴向探测。";
$("top").style.marginBottom = "15px";
$("table")
  .querySelectorAll("tbody tr")
  .forEach((r, i) => (r.cells[0].textContent = labels[arms[i]]));
$("meta").textContent =
  "KiCad " +
  data.kicad +
  "　·　" +
  totals.n +
  " 组　·　" +
  arms.map((a) => totals[a].passed).join(" → ") +
  " 组通过";
const distinct = Object.values(data.cases).reduce(
  (n, board) =>
    n + new Set(board.rows.flatMap((r) => r.attempts.map((t) => JSON.stringify(t.proposal)))).size,
  0,
);
const count = persistence
  ? groups.flatMap((g) => g.escapes).length
  : groups.flatMap((g) => g.translations).filter((t) => t.movers.length === 1).length;
$("summary").textContent +=
  " 两种策略共提交 " +
  arms.reduce((n, a) => n + totals[a].attempts, 0) +
  " 次，按板去重后有 " +
  distinct +
  " 个方案。" +
  (persistence
    ? "连续碰撞恢复共触发 " + count + " 次。"
    : "双侧规则共跳过 " + count + " 次单侧重复碰撞后的同步平移机会。");

function recoveryNote(group) {
  const events = group.escapes || group.translations;
  $("drift").hidden = !events.length;
  if (!events.length) return;
  const e = events.find((t) => t.submission === steps[1] + 1) || events[0];
  const offset = " [" + e.offset.join(", ") + "] 格";
  if (persistence) {
    const why = e.contacts
      .map(
        ([m, fixed, kind, net]) =>
          m +
          " × " +
          fixed +
          "，" +
          net +
          "（" +
          ({ pad: "焊盘", track: "走线", via: "过孔" }[kind] || kind) +
          "）间距不足",
      )
      .join("、");
    $("drift").textContent =
      "第 " +
      (e.submission - 2) +
      "、" +
      (e.submission - 1) +
      " 次提交　" +
      why +
      "。换位后仍受阻，第 " +
      e.submission +
      " 次提交尝试同步平移" +
      offset +
      "。";
    if (group.axis_change) {
      const t = group.axis_change,
        note = document.createElement("span");
      note.textContent =
        "第 3 次平移后仅剩焊盘间距冲突（" +
        [...new Set(t.conflicts.map(([ref, , net]) => ref + " / " + net))].join("、") +
        "）。右侧第 4 次换轴，在公开几何允许的位置中选择短距离平移 [" +
        t.offset.join(", ") +
        "] 格。";
      $("drift").appendChild(note);
    }
    if (group.turn) {
      const t = group.turn;
      const note = document.createElement("span");
      note.textContent =
        "第 " +
        (t.submission - 1) +
        " 次平移后，" +
        t.hits.map((p) => p.join(" × ")).join("、") +
        (arms.includes("transverse") ? "。两侧第 " : "。右侧第 ") +
        t.submission +
        " 次保持移动距离，改为 [" +
        t.offset.join(", ") +
        "] 格。";
      $("drift").appendChild(note);
    }
  } else {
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
      offset +
      "。本组共有 " +
      events.length +
      " 次平移机会。";
  }
}

function focusSites() {
  const group = groups[index],
    rows = pair(group),
    view = data.cases[group.case].view;
  sitesBar.querySelectorAll("button").forEach((b, i) => {
    b.setAttribute("aria-pressed", String(i === zoom));
    if (i < 2) b.textContent = view.order.start[i][0] + " 局部";
  });
  recoveryNote(group);
  document.querySelectorAll("#info article").forEach((article, side) => {
    const trial = rows[side].attempts[steps[side]];
    if (!trial) return;
    const svg = article.querySelector("svg"),
      unit = view.order.grid_mm;
    const [cx, cy] = zoom === 2 ? [0, 0] : view.order.start[zoom].slice(1, 3);
    if (zoom !== 2) svg.setAttribute("viewBox", [cx - 6, cy - 3.7, 12, 7.4].join(" "));
    const layer = svg.querySelector(":scope > rect"),
      tile = "grid-" + side,
      hatch = "overlap-" + side;
    svg.querySelector("pattern").id = tile;
    layer.setAttribute("fill", "url(#" + tile + ")");
    const defs = svg.querySelector("defs");
    defs.insertAdjacentHTML(
      "beforeend",
      '<pattern id="' +
        hatch +
        '" width=".16" height=".16" patternTransform="rotate(45)" patternUnits="userSpaceOnUse"><rect width=".065" height=".16" fill="#ff9189"/></pattern>',
    );
    const reply = rows[side].replies[steps[side]];
    const overlaps = reply.problems?.overlaps || [];
    let under = "",
      over = "";
    Object.entries(data.courtyards[group.case]).forEach(([ref, points], i) => {
      const coords = points.map((p) => p.join(",")).join(" ");
      const poly = '<polygon points="' + coords + '"/>';
      const clipId = "clip-" + side + "-" + i;
      under +=
        '<g fill="#405657" fill-opacity=".63" stroke="#9cb4b5" stroke-width=".03">' + poly + "</g>";
      if (zoom !== 2) {
        const xs = points.map((p) => p[0]),
          ys = points.map((p) => p[1]);
        const clamp = (n, l, r) => Math.max(l, Math.min(r, n));
        const lx = clamp(cx - 1.6, Math.min(...xs) + 0.15, Math.max(...xs) - 0.65);
        const ly = clamp(cy + 2.32, Math.min(...ys) + 0.37, Math.max(...ys) - 0.17);
        under +=
          '<text x="' +
          lx +
          '" y="' +
          ly +
          '" font-size=".32" fill="#dae9e9">' +
          esc(ref) +
          "</text>";
      }
      if (!overlaps.some((hit) => hit.includes(ref))) return;
      defs.insertAdjacentHTML("beforeend", '<clipPath id="' + clipId + '">' + poly + "</clipPath>");
      view.bodies.forEach((body, j) => {
        const mover = view.order.start[j][0];
        if (!overlaps.some((hit) => hit.includes(mover) && hit.includes(ref))) return;
        const delta = j ? trial.proposal.b : trial.proposal.a;
        const [a, b, u, v] = body.map((n, k) => n + delta[k % 2] * unit);
        over +=
          '<rect class="overlap" x="' +
          a +
          '" y="' +
          b +
          '" width="' +
          (u - a) +
          '" height="' +
          (v - b) +
          '" clip-path="url(#' +
          clipId +
          ')" fill="url(#' +
          hatch +
          ')" stroke="#ff9189" stroke-width=".035"/>';
      });
    });
    layer.insertAdjacentHTML("afterend", under);
    svg.insertAdjacentHTML("beforeend", over);
    if (reply.stage === "grade") {
      article.querySelector("p").textContent +=
        "　·　DRC 错误 " + reply.errors + "，断网 " + reply.opens;
    } else if (reply.problems?.pad_clearance) {
      const nets = [...new Set(reply.problems.pad_clearance.map((x) => x[2]))];
      article.querySelector("p").textContent += "　·　焊盘间距不足 " + nets.join("、");
    }
  });
}
