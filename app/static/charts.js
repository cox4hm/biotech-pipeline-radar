/* Tiny dependency-free SVG charts: vertical bars and horizontal bars.
   Everything is drawn from data, so the page works with no internet access. */
"use strict";

const Charts = (() => {
  const NS = "http://www.w3.org/2000/svg";

  function money(v, digits = 1) {
    if (v === null || v === undefined || isNaN(v)) return "–";
    const n = Number(v), a = Math.abs(n);
    if (a >= 1e9) return "$" + (n / 1e9).toFixed(digits) + "B";
    if (a >= 1e6) return "$" + (n / 1e6).toFixed(digits) + "M";
    if (a >= 1e3) return "$" + (n / 1e3).toFixed(0) + "K";
    return "$" + n.toFixed(0);
  }

  function svgEl(tag, attrs = {}, text) {
    const node = document.createElementNS(NS, tag);
    for (const [k, v] of Object.entries(attrs)) node.setAttribute(k, v);
    if (text !== undefined) node.textContent = text;
    return node;
  }

  function niceMax(v) {
    if (v <= 0) return 1;
    const p = Math.pow(10, Math.floor(Math.log10(v)));
    for (const m of [1, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10]) if (m * p >= v) return m * p;
    return 10 * p;
  }

  function empty(el, msg = "No data yet. Run the loader to fill this in.") {
    el.innerHTML = "";
    const d = document.createElement("div");
    d.className = "empty";
    d.textContent = msg;
    el.appendChild(d);
  }

  /** Vertical bars. opts: labels[], values[], faded[], tooltips[], tickEvery, format, height, alt */
  function bars(el, opts) {
    const values = opts.values || [];
    if (!values.length) return empty(el);
    const W = Math.max(el.clientWidth || 600, 280);
    const H = opts.height || 260;
    const m = { t: 10, r: 8, b: 26, l: 54 };
    const iw = W - m.l - m.r, ih = H - m.t - m.b;
    const max = niceMax(Math.max(...values.map((v) => Math.max(0, v))));
    const fmt = opts.format || money;
    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": opts.aria || "bar chart" });

    for (let i = 0; i <= 4; i++) {
      const y = m.t + ih - (ih * i) / 4;
      svg.appendChild(svgEl("line", { x1: m.l, x2: W - m.r, y1: y, y2: y, class: "gridline" }));
      svg.appendChild(svgEl("text", { x: m.l - 6, y: y + 4, "text-anchor": "end" }, fmt((max * i) / 4, 0)));
    }
    const step = iw / values.length;
    const bw = Math.max(1, step * (values.length > 40 ? 0.8 : 0.66));
    const every = opts.tickEvery || Math.ceil(values.length / 10);
    values.forEach((v, i) => {
      const h = (Math.max(0, v) / max) * ih;
      const x = m.l + i * step + (step - bw) / 2;
      const cls = "bar" + (opts.faded && opts.faded[i] ? " faded" : "") + (opts.alt ? " alt" : "");
      const r = svgEl("rect", { x, y: m.t + ih - h, width: bw, height: Math.max(h, 0.5), class: cls, rx: Math.min(2, bw / 3) });
      r.appendChild(svgEl("title", {}, (opts.tooltips && opts.tooltips[i]) || `${opts.labels[i]}: ${fmt(v)}`));
      svg.appendChild(r);
      if (i % every === 0) {
        svg.appendChild(svgEl("text", { x: x + bw / 2, y: H - 8, "text-anchor": "middle" }, opts.labels[i]));
      }
    });
    el.innerHTML = "";
    el.appendChild(svg);
    if (opts.legend) {
      const lg = document.createElement("div");
      lg.className = "legend";
      lg.innerHTML = opts.legend;
      el.appendChild(lg);
    }
  }

  /** Horizontal bars. opts: items[{label, value, note}], format, alt, labelWidth */
  function hbars(el, opts) {
    const items = (opts.items || []).filter((d) => d.value !== null && d.value !== undefined);
    if (!items.length) return empty(el);
    const W = Math.max(el.clientWidth || 500, 280);
    const rowH = 26;
    const lw = Math.min(opts.labelWidth || 190, W * 0.45);
    const vw = 70;
    const H = items.length * rowH + 6;
    const max = Math.max(...items.map((d) => d.value), 1);
    const fmt = opts.format || money;
    const svg = svgEl("svg", { viewBox: `0 0 ${W} ${H}`, role: "img", "aria-label": opts.aria || "bar chart" });
    items.forEach((d, i) => {
      const y = i * rowH + 3;
      const label = d.label.length > 30 ? d.label.slice(0, 29) + "…" : d.label;
      const t = svgEl("text", { x: 0, y: y + 15, class: "hlabel" }, label);
      t.appendChild(svgEl("title", {}, d.label));
      svg.appendChild(t);
      const w = Math.max(1, ((W - lw - vw) * Math.max(0, d.value)) / max);
      const r = svgEl("rect", { x: lw, y: y + 3, width: w, height: rowH - 9, rx: 3, class: "bar" + (opts.alt ? " alt" : "") });
      r.appendChild(svgEl("title", {}, `${d.label}: ${fmt(d.value)}${d.note ? " · " + d.note : ""}`));
      svg.appendChild(r);
      svg.appendChild(svgEl("text", { x: lw + w + 6, y: y + 15, class: "hvalue" }, fmt(d.value)));
    });
    el.innerHTML = "";
    el.appendChild(svg);
  }

  return { bars, hbars, money, empty };
})();
