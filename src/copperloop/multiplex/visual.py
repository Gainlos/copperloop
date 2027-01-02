"""Standalone inline drawings of the synthetic multiplex fixture and its endpoint data."""

from html import escape
from math import isclose

from sexpdata import Symbol, loads

from copperloop.multiplex import carrier, drawing, layout, limits

_INK = "#17323a"
_MUTED = "#536a72"
_GREEN = "#007564"
_AMBER = "#995409"
_PAPER = "#fbfcfa"
_HAIR = "#d7e2df"
_FONT = "system-ui, -apple-system, PingFang SC, Microsoft YaHei, sans-serif"


def _n(x):
    return f"{x:.5f}".rstrip("0").rstrip(".") or "0"


class _Art:
    """Avoid document-wide selectors and IDs, including gradients, markers and clips."""

    def __init__(self, h, title, description):
        self.parts = [
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 640 {h}" width="100%" '
            f'role="img" aria-label="{escape(title)}" font-family="{_FONT}" '
            'stroke-linejoin="round" stroke-linecap="round">',
            f"<title>{escape(title)}</title><desc>{escape(description)}</desc>",
        ]
        self.rect(0, 0, 640, h, _PAPER, r=14)

    def rect(self, x, y, w, h, fill, stroke="none", weight=1, r=0):
        self.parts.append(
            f'<rect x="{_n(x)}" y="{_n(y)}" width="{_n(w)}" height="{_n(h)}" '
            f'rx="{_n(r)}" fill="{fill}" stroke="{stroke}" stroke-width="{_n(weight)}"/>'
        )

    def line(self, x, y, u, v, color=_INK, weight=2, dash=""):
        pattern = f' stroke-dasharray="{dash}"' if dash else ""
        self.parts.append(
            f'<line x1="{_n(x)}" y1="{_n(y)}" x2="{_n(u)}" y2="{_n(v)}" '
            f'stroke="{color}" stroke-width="{_n(weight)}"{pattern}/>'
        )

    def dot(self, x, y, r, fill, stroke="none", weight=1):
        self.parts.append(
            f'<circle cx="{_n(x)}" cy="{_n(y)}" r="{_n(r)}" fill="{fill}" '
            f'stroke="{stroke}" stroke-width="{_n(weight)}"/>'
        )

    def text(self, x, y, value, size=18, color=_INK, anchor="middle", weight=500):
        self.parts.append(
            f'<text x="{_n(x)}" y="{_n(y)}" text-anchor="{anchor}" fill="{color}" '
            f'font-size="{size}" font-weight="{weight}">{escape(str(value))}</text>'
        )

    def svg(self):
        return "".join([*self.parts, "</svg>"])


def _ground(g, x, y):
    for i, radius in enumerate((13, 8, 3)):
        g.line(x - radius, y + i * 5, x + radius, y + i * 5, _MUTED, 2.2)


def circuit(design: list) -> str:
    """Draw both legacy loads and the added passive network up to bare TP1."""
    limits.validate("balanced", design)
    parts = drawing.parts(list(design))
    isolated = parts[2]["nets"] == ["M", "P"]
    mode = "R5 串接采样端" if isolated else "R5 并联下拉"
    caption = "M 经 R5 接 P" if isolated else "R5 与 C1 从 P 并联接地"
    g = _Art(
        368,
        f"双路 GPIO 采样电路 · {mode}",
        f"J1 的 A、B 各有 100 kΩ 下拉。两路分别通过 R3、R4 汇合。{caption}。TP1 为 ADC 采样点。"
        f"R3、R4、R5 分别为 {design[1]}、{design[2]}、{design[3]} kΩ，C1 为 {design[4]} pF。",
    )
    g.text(23, 33, mode, 21, _INK, "start", 700)
    for x, label, col in ((348, "原有", _MUTED), (442, "新增", _GREEN), (536, "R5 支路", _AMBER)):
        g.line(x, 26, x + 19, 26, col, 3)
        g.text(x + 27, 32, label, 16, col, "start", 600)
    g.line(23, 49, 617, 49, _HAIR, 1)
    # J1.1 and J1.3 see the original R1/R2 loads before the weighting resistors.
    for i, (net, y) in enumerate((("A", 102), ("B", 231))):
        g.text(83, y - 4, f"GPIO {net}", 18, _INK, "end", 650)
        g.text(83, y + 17, f"J1.{1 + 2 * i}", 16, _MUTED, "end")
        g.line(101, y, 145, y, _MUTED, 2.6)
        g.dot(101, y, 5, _PAPER, _MUTED, 2.5)
        g.line(145, y, 145, y + 20, _MUTED, 2.4)
        g.line(145, y + 58, 145, y + 78, _MUTED, 2.4)
        g.rect(136, y + 20, 18, 38, _PAPER, _MUTED, 2.4)
        ref = f"R{i + 1}"
        g.text(121, y + 36, ref, 17, _MUTED, "end", 650)
        g.text(121, y + 57, carrier.VALUES[ref][:-1] + " kΩ", 17, _MUTED, "end")
        _ground(g, 145, y + 78)
        g.line(145, y, 206, y, _GREEN, 2.7)
        g.line(266, y, 316, y, _GREEN, 2.7)
        g.dot(145, y, 4.7, _INK)
        g.rect(206, y - 10, 60, 20, "#e1f4ed", _GREEN, 2.5)
        g.text(236, y - 19, parts[i]["ref"], 18, _GREEN, weight=700)
        g.text(236, y + 35, f"{design[1 + i]} kΩ", 18)
    mid = 166
    g.line(316, 102, 316, 231, _GREEN, 2.7)
    g.line(316, mid, 376 if isolated else 587, mid, _GREEN, 2.7)
    g.dot(316, mid, 5, _GREEN)
    if isolated:
        g.line(436, mid, 587, mid, _GREEN, 2.7)
        g.text(332, 151, "M", 18, _GREEN, weight=700)
        g.rect(376, mid - 10, 60, 20, "#fff1d5", _AMBER, 2.5)
        g.text(406, mid - 19, "R5", 18, _AMBER, weight=700)
        g.text(406, mid + 35, f"{design[3]} kΩ", 18)
    else:
        g.line(410, mid, 410, 208, _AMBER, 2.7)
        g.line(410, 252, 410, 295, _AMBER, 2.7)
        g.dot(410, mid, 5, _AMBER)
        g.rect(400, 208, 20, 44, "#fff1d5", _AMBER, 2.5)
        g.text(431, 225, "R5", 18, _AMBER, "start", 700)
        g.text(431, 247, f"{design[3]} kΩ", 17, _INK, "start")
        _ground(g, 410, 295)
    g.line(530, mid, 530, 222, _GREEN, 2.7)
    g.line(530, 234, 530, 295, _GREEN, 2.7)
    for y in (222, 234):
        g.line(514, y, 546, y, _GREEN, 3.5)
    _ground(g, 530, 295)
    g.dot(530, mid, 5, _GREEN)
    g.text(530, 148, "P", 18, _GREEN, weight=700)
    g.text(556, 225, "C1", 18, _GREEN, "start", 700)
    g.text(556, 247, f"{design[4]} pF", 17, _INK, "start")
    g.dot(587, mid, 9, _PAPER, _GREEN, 3.5)
    g.text(587, 127, "TP1", 19, _GREEN, weight=700)
    g.text(587, 148, "ADC", 16, _MUTED)
    g.line(23, 330, 617, 330, _HAIR, 1)
    g.text(23, 356, "J1.2  共地", 17, _MUTED, "start")
    g.text(617, 356, "R3–R5  ±1%     ·     C1  ±5%", 17, _MUTED, "end")
    return g.svg()


def _rows(node, name):
    return [v for v in node[1:] if type(v) is list and v and v[0] == Symbol(name)]


def _field(node, name):
    (row,) = _rows(node, name)
    return row[1:]


def _components(pcb):
    """Extract only the synthetic board's placed pads in KiCad top projection."""
    placed = {}
    for fp in _rows(pcb, "footprint"):
        ref = next(p[2] for p in _rows(fp, "property") if p[1] == "Reference")
        x, y, angle = _field(fp, "at")
        if angle not in (0, 180):
            raise ValueError("unsupported_footprint_rotation")
        sign = 1 if angle == 0 else -1
        pads = []
        for pad in _rows(fp, "pad"):
            dx, dy = _field(pad, "at")[:2]
            w, h = _field(pad, "size")
            drill = _field(pad, "drill")[0] if _rows(pad, "drill") else 0
            pads.append((x + sign * dx, y + sign * dy, w, h, str(pad[3]), drill))
        placed[ref] = (x, y, pads)
    return placed


def board(design: list, site: int) -> str:
    """Use the synthetic in-memory layout, without reading a project or a cache."""
    limits.validate("balanced", design)
    raw = layout.files(list(design), site)[carrier.PCB]
    pcb = loads(raw.decode())
    parts = _components(pcb)
    tx, ty, _ = parts["TP1"]
    left, top, right, bottom = carrier.OUTLINE
    scale = 13

    def x(v):
        return 27.5 + (v - left) * scale

    def y(v):
        return 51 + (v - top) * scale

    g = _Art(
        368,
        f"合成板俯视图 · 接触位 {site}",
        f"TP1 中心坐标为 ({tx:.1f}, {ty:.1f}) mm。正背铜线叠加，省略地平面。下方编号为夹具候选位置。",
    )
    g.text(24, 33, f"接触位  {site:02d}", 21, _INK, "start", 700)
    g.text(616, 32, f"TP1   ( {tx:.1f},  {ty:.1f} ) mm", 18, _GREEN, "end", 650)
    silver, teal, gold = "#a0c1ce", "#63e2c0", "#ffc675"
    surface = "#133740"
    g.rect(x(left), y(top), (right - left) * scale, (bottom - top) * scale, surface, "#092d36", 1)
    for i in range(left + 5, right, 5):
        g.line(x(i), y(top), x(i), y(bottom), "#21464e", 1)
    for i in range(top + 5, bottom, 5):
        g.line(x(left), y(i), x(right), y(i), "#21464e", 1)
    for edge in _rows(pcb, "segment"):
        (name,) = _field(edge, "net")
        (layer,) = _field(edge, "layer")
        (width,) = _field(edge, "width")
        a, b = _field(edge, "start")
        c, d = _field(edge, "end")
        color = silver if layer == "F.Cu" else (gold if name == "P" else teal)
        g.line(x(a), y(b), x(c), y(d), color, scale * width)
    # Render the land sizes and drill diameters from the same native footprint rows.
    for ref, (cx, cy, pads) in parts.items():
        u, v = x(cx), y(cy)
        old = ref in carrier.LOCATIONS
        if ref == "J1":
            g.rect(u - 16.25, v - 68.25, 32.5, 136.5, "none", "#7397a3", 1.1, 3)
        elif ref != "TP1":
            body = "#bd955e" if ref == "C1" else ("#35545f" if old else "#103133")
            g.rect(u - 10.4, v - 5.2, 20.8, 10.4, body, silver if old else teal, 1.3, 1)
        else:
            g.dot(u, v, 15, "none", gold, 1.5)
        for px, py, w, h, shape, drill in pads:
            a, b = x(px), y(py)
            fill = gold if ref == "TP1" else ("#c0d5da" if old else "#d7f5eb")
            if shape == "circle":
                g.dot(a, b, w * scale / 2, fill)
            else:
                radius = min(w, h) * scale / 4 if shape == "roundrect" else 0
                g.rect(a - w * scale / 2, b - h * scale / 2, w * scale, h * scale, fill, r=radius)
            if drill:
                g.dot(a, b, drill * scale / 2, "#051f27")
        if ref == "TP1":
            g.text(u + 22, v + 6, ref, 18, gold, "start", 700)
        else:
            offset = {"R1": -18, "R2": 29, "R3": -18, "R4": 29, "R5": 31, "C1": -18, "J1": -75}[ref]
            g.text(u, v + offset, ref, 17, "#c4d7df" if old else "#e1fff4", weight=650)
    for net, (px, py) in carrier.PADS.items():
        g.text(x(px) + 22, y(py) - 7 if net != "GND" else y(py) + 6, net, 16, silver, "start", 650)
    g.line(x(tx), y(ty) + 18, x(tx), 272, gold, 1.4, "4 4")
    g.text(44, 296, "夹具位号", 17, "#c4d7df", "start")
    for i in layout.SITES:
        # Contact pitch is 2.5 mm; anchor the row to the actual TP1 center.
        xx = x(tx) + (i - site) * 2.5 * scale
        if i == site:
            g.dot(xx, 290, 13, gold)
        g.text(
            xx, 296, str(i), 16, surface if i == site else silver, weight=700 if i == site else 500
        )
    for u, legend, color in (
        (27, "正面旧线", "#58798b"),
        (148, "背面新线", _GREEN),
        (270, "采样 P", _AMBER),
    ):
        g.line(u, 339, u + 17, 339, color, 3)
        g.text(u + 25, 345, legend, 17, _INK, "start")
    g.text(615, 345, "45 × 20 mm · 省略地铜", 17, _MUTED, "end")
    return g.svg()


def _intervals(measurement):
    """Take only normalized numbers from a direct nodal.measure result."""

    def ratio(value):
        return type(value) in (int, float) and 0 <= value <= 1

    try:
        spans = measurement["bands"]
        cuts = measurement["thresholds"]
        gap = measurement["metrics"]["gap"]
        valid = (
            type(spans) is list
            and len(spans) == 4
            and all(
                type(row) is list and len(row) == 2 and all(map(ratio, row)) and row[0] <= row[1]
                for row in spans
            )
            and type(cuts) is list
            and len(cuts) == 3
            and all(map(ratio, cuts))
            and type(gap) in (int, float)
            and -2 <= gap <= 1
            and type(measurement["failures"]) is list
            and all(
                isclose(t, (spans[i][1] + spans[i + 1][0]) / 2, abs_tol=1e-9)
                for i, t in enumerate(cuts)
            )
        )
    except (TypeError, KeyError):
        valid = False
    if not valid:
        raise ValueError("expected_nodal_measurement")
    return spans, cuts, gap, "gap" in measurement["failures"]


def bands(measurement: dict) -> str:
    """Endpoint intervals at P as fractions of VDD. Keep the actual AB ordering."""
    spans, cuts, gap, failed = _intervals(measurement)
    title = "四态 ADC 电平与固定阈值"
    ranges = "，".join(
        f"{code} 为 {low:.4f} 至 {high:.4f}"
        for code, (low, high) in zip(limits.ORDER, spans, strict=True)
    )
    levels = "、".join(f"{value:.4f}" for value in cuts)
    status = "不足" if failed else "达标"
    g = _Art(
        368,
        title,
        f"电平以 VDD 为单位。{ranges}。固定阈值依次为 {levels}。"
        f"扣除误差后的最小净间隔为 {gap:.4f}，间隔{status}。",
    )
    g.text(22, 33, "直流电平  P / VDD", 20, _INK, "start", 700)
    g.text(
        618,
        32,
        f"最小净间隔  {gap:.4f}   ·   {status}",
        18,
        "#a34632" if failed else _GREEN,
        "end",
        650,
    )
    g.line(22, 49, 618, 49, _HAIR, 1)
    g.text(38, 76, "AB", 16, _MUTED, weight=650)
    g.text(615, 76, "下限 — 上限", 16, _MUTED, "end")

    def x(value):
        return 81 + 364 * value

    def y(i):
        return 107 + 45 * i

    for i, tick in enumerate(("0", "0.25", "0.50", "0.75", "1")):
        pos = x(i / 4)
        g.line(pos, 87, pos, 259, "#dbe5e4", 1)
        g.text(pos, 76, tick, 16, _MUTED)
    for i, (a, b) in enumerate(spans):
        u, v = x(a), x(b)
        h = y(i)
        g.text(38, h + 6, limits.ORDER[i], 20, _INK, weight=700)
        g.line(x(0), h, x(1), h, "#dce6e3", 2)
        if u == v:
            g.dot(u, h, 6, _GREEN)
        else:
            g.rect(u, h - 7, v - u, 14, "#81d3ba")
            for mark in (u, v):
                g.line(mark, h - 8, mark, h + 8, _GREEN, 2.6)
        g.text(617, h + 6, f"{a:.4f} – {b:.4f}", 17, _INK, "end", 550)
    # Separate adjacent-row markers keep all three cuts legible even when a
    # failing design has nearly coincident or non-monotonic thresholds.
    for i, cut in enumerate(cuts):
        u, v = x(cut), y(i) + 22.5
        g.line(u, y(i) + 2, u, y(i + 1) - 2, _AMBER, 1.7, "3 4")
        g.dot(u, v, 4.5, _AMBER)
        left = cut > 0.89
        g.text(
            u - 9 if left else u + 9,
            v + 5,
            f"T{i + 1}",
            15,
            _AMBER,
            "end" if left else "start",
            650,
        )
    g.rect(21, 272, 598, 48, "#fbf1df", r=8)
    g.text(37, 302, "固定阈值", 17, _AMBER, "start", 650)
    for i, cut in enumerate(cuts):
        u = 150 + i * 157
        g.line(u - 18, 284, u - 18, 308, "#ebd8b8", 1)
        g.text(u, 302, f"T{i + 1}", 17, _AMBER, "start", 650)
        g.text(u + 39, 303, f"{cut:.4f}", 19, _INK, "start", 650)
    g.text(22, 348, "净间隔已扣除 ADC 误差与采样残差", 16, _MUTED, "start")
    g.text(618, 348, "数值均按 VDD 归一", 16, _MUTED, "end")
    return g.svg()
