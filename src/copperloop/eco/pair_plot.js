      function draw(v, t) {
        const o = v.order,
          p = t.proposal,
          [x, y, u, w] = o.window;
        const W = u - x,
          H = w - y;
        const colors = ["#47e0c1", "#ffbd69"];
        let ink = "";
        const rect = (b, fill, stroke, dash = "") =>
          '<rect x="' +
          b[0] +
          '" y="' +
          b[1] +
          '" width="' +
          (b[2] - b[0]) +
          '" height="' +
          (b[3] - b[1]) +
          '" rx=".08" fill="' +
          fill +
          '" stroke="' +
          stroke +
          '" stroke-width=".042" stroke-dasharray="' +
          dash +
          '"/>';
        for (const s of o.slots) ink += rect(s, "#983c46", "#ff9393");
        const delta = [p.a, p.b].map((d) => d.map((k) => k * o.grid_mm));
        v.bodies.forEach((b, i) => {
          const m = b.map((n, j) => n + delta[i][j % 2]);
          ink += rect(b, "none", "#98aba7", ".12 .12") + rect(m, "#284b47", colors[i]);
          ink +=
            '<text text-anchor="middle" fill="white" x="' +
            (m[0] + m[2]) / 2 +
            '" y="' +
            ((m[1] + m[3]) / 2 + 0.1) +
            '" font-size=".29">' +
            esc(o.start[i][0]) +
            "</text>";
        });
        (t.grade?.routes || []).forEach((r, i) =>
          r.segments.forEach(([a, b]) => {
            ink +=
              '<line x1="' +
              a[0] +
              '" y1="' +
              a[1] +
              '" x2="' +
              b[0] +
              '" y2="' +
              b[1] +
              '" stroke="' +
              colors[i >> 1] +
              '" stroke-width="' +
              o.width +
              '" stroke-linecap="round"/>';
          }),
        );
        v.pins.forEach((pins, i) =>
          Object.entries(pins).forEach(([name, xy]) => {
            const j = i >> 1,
              shifted = name.startsWith(o.start[j][0] + ".");
            const [cx, cy] = xy.map((n, k) => n + (shifted ? delta[j][k] : 0));
            ink +=
              '<circle cx="' +
              cx +
              '" cy="' +
              cy +
              '" r=".145" fill="#102e2c" stroke="' +
              colors[j] +
              '" stroke-width=".075"/>';
          }),
        );
        return (
          '<svg role="img" aria-label="可编辑走线与元件位置" viewBox="' +
          [x - 0.15, y - 0.15, W + 0.3, H + 0.3].join(" ") +
          '"><defs><pattern id="grid" width="1" height="1" patternUnits="userSpaceOnUse"><path d="M0 1V0H1" stroke="#32534d" stroke-width=".025" fill="none"/></pattern></defs><rect x="' +
          x +
          '" y="' +
          y +
          '" width="' +
          W +
          '" height="' +
          H +
          '" fill="url(#grid)"/>' +
          ink +
          '</svg><footer><i class="a"></i>通道 A <i class="b"></i>通道 B <i class="slot"></i>夹具禁入区　虚线为原位 · 每格 1 mm</footer>'
        );
      }
