/* Company pipelines: every medicine a sponsor is testing, by how far along it is. */
"use strict";

const Pipelines = (() => {
  const $ = (id) => document.getElementById(id);
  const PL = { name: null, data: null, all: false, seq: 0 };
  const SHOW = 12;                       // programs shown before "Show all"
  const RANKS = [0.5, 1, 1.5, 2, 2.5, 3];
  const reduced = () => window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function el(tag, attrs = {}, ...kids) {
    const n = document.createElement(tag);
    for (const [k, v] of Object.entries(attrs)) {
      if (k === "class") n.className = v;
      else if (k === "text") n.textContent = v;
      else if (k === "style") n.setAttribute("style", v);
      else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
      else if (v !== false && v !== null && v !== undefined) n.setAttribute(k, v === true ? "" : v);
    }
    for (const kid of kids.flat()) if (kid !== null && kid !== undefined && kid !== false) n.append(kid);
    return n;
  }
  const kindOf = (cls) => sponsorKind(cls) || "Sponsor";
  const width = (rank) => `${(100 * rank) / 3}%`;

  function syncUrl() {
    const u = new URL(location.href);
    if (PL.name && PL.name !== PL.default) u.searchParams.set("company", PL.name);
    else u.searchParams.delete("company");
    try { history.replaceState(null, "", u.pathname + u.search + location.hash); } catch (e) { /* ignore */ }
  }

  async function show(name, scroll = false) {
    if (!name) return;
    const my = ++PL.seq;
    PL.name = name;
    PL.all = false;
    syncUrl();
    for (const c of $("pl-chips").querySelectorAll("button")) c.setAttribute("aria-pressed", String(c.dataset.name === name));
    $("pl-out").classList.add("loading");
    if (scroll) $("pipelines").scrollIntoView({ behavior: reduced() ? "auto" : "smooth", block: "start" });
    let d;
    try {
      d = await getJSON(`/api/sponsor?name=${encodeURIComponent(name)}`);
    } catch (e) {
      if (my !== PL.seq) return;
      $("pl-out").classList.remove("loading");
      $("pl-head").replaceChildren(el("h3", { text: name }),
        el("p", { class: "empty", text: "No active Phase 1 to Phase 3 trials for this sponsor. It may only run approved-medicine (Phase 4), device or observational studies." }));
      for (const id of ["pl-rows", "pl-areas", "pl-mods", "pl-phases"]) $(id).replaceChildren();
      $("pl-more").hidden = true;
      return;
    }
    if (my !== PL.seq) return;
    PL.data = d;
    $("pl-out").classList.remove("loading");
    render();
  }

  function render() {
    const d = PL.data;
    $("pl-head").replaceChildren(
      el("div", { class: "pl-title" },
        el("h3", { text: d.sponsor }),
        el("span", { class: "pl-kind", text: kindOf(d.sponsor_class) })),
      el("div", { class: "d-stats" },
        el("div", {}, el("b", { text: num(d.programs_count) }), el("span", { text: d.programs_count === 1 ? "medicine in testing" : "medicines in testing" })),
        el("div", {}, el("b", { text: num(d.late_programs) }), el("span", { text: "in late-stage trials" })),
        el("div", {}, el("b", { text: num(d.trials) }), el("span", { text: "active Phase 1–3 trials" })),
        el("div", {}, el("b", { text: compact(d.patients) }), el("span", { text: "patients planned" }))));

    const rows = $("pl-rows");
    rows.replaceChildren();
    const list = PL.all ? d.programs : d.programs.slice(0, SHOW);
    list.forEach((p, i) => rows.appendChild(programRow(p, i)));
    const more = $("pl-more");
    const total = d.programs.length;
    more.hidden = total <= SHOW;
    more.textContent = PL.all ? "Show fewer" : `Show all ${num(total)}${d.programs_count > total ? ` of ${num(d.programs_count)}` : ""} medicines`;
    // grow the bars in from the left, one after another
    if (!reduced()) {
      requestAnimationFrame(() => requestAnimationFrame(() => {
        rows.querySelectorAll(".pl-bar").forEach((b) => b.style.width = b.dataset.w);
      }));
    }

    Viz.hbars($("pl-areas"), d.areas.map((a) => ({ label: a.area, value: a.trials })));
    $("pl-areas").querySelectorAll(".hb").forEach((row, i) => {
      const b = row.querySelector(".b");
      if (b && d.areas[i]) b.style.background = cat(d.areas[i].area).color;
    });
    Viz.hbars($("pl-mods"), d.modalities.map((m) => ({ label: m.modality, value: m.trials })), { alt: true });
    Viz.hbars($("pl-phases"), d.phases.map((p) => ({ label: p.phase, value: p.trials })), { alt: true });
  }

  function programRow(p, i) {
    const c = cat(p.area);
    const conditions = p.conditions.map(friendly).join(", ") + (p.more_conditions ? ` and ${p.more_conditions} more` : "");
    const bar = el("i", { class: "pl-bar", "data-w": width(p.phase_rank),
                          style: `--c:${c.color};width:${reduced() ? width(p.phase_rank) : "0"};transition-delay:${Math.min(i, 14) * 35}ms` });
    const trials = el("ul", { class: "pl-trials", hidden: true },
      p.trials.slice(0, 6).map((t) => el("li", {},
        el("a", { href: `https://clinicaltrials.gov/study/${t.nct_id}`, "data-nct": t.nct_id,
                  onclick: (e) => {
                    if (e.metaKey || e.ctrlKey || e.shiftKey) return;
                    e.preventDefault();
                    state.lastFocus = e.currentTarget;
                    Trials.openTrial(t.nct_id, null, e.currentTarget);
                  } }, t.acronym || t.title),
        el("span", { class: "meta", text: `${t.phase_name} · ${t.status_label}${t.enrollment ? ` · ${num(t.enrollment)} patients` : ""}${t.primary_completion_date ? ` · main results ${monthYear(t.primary_completion_date)}` : ""}` }))),
      p.trials.length > 6 ? el("li", { class: "pl-all" }, el("button", { type: "button", class: "btn quiet",
        onclick: (e) => { state.lastFocus = e.currentTarget; Trials.openList({ q: p.name, status: "active" }, e.currentTarget); } },
        `See all ${num(p.trials.length)} trials of ${p.name}`)) : null);
    const btn = el("button", { type: "button", class: "pl-btn", "aria-expanded": "false",
                               title: `${p.name}: furthest along in ${p.phase_name}` },
      el("span", { class: "pl-name" },
        el("b", { text: p.name }),
        el("small", {}, el("span", { class: "dot", style: `background:${c.color}` }), conditions || c.short)),
      el("span", { class: "pl-track" }, bar, el("span", { class: "pl-ph", text: p.phase_name })),
      el("span", { class: "pl-n", text: `${num(p.count)} trial${p.count > 1 ? "s" : ""}` }));
    btn.addEventListener("click", () => {
      const open = btn.getAttribute("aria-expanded") === "true";
      btn.setAttribute("aria-expanded", String(!open));
      trials.hidden = open;
    });
    return el("li", { class: "pl-row" }, btn, trials);
  }

  // ---------------------------------------------------------------- search
  function wireSearch() {
    const input = $("pl-search"), ul = $("pl-results");
    let timer = null, items = [], active = -1;
    const close = () => { ul.hidden = true; input.setAttribute("aria-expanded", "false"); active = -1; };
    const pick = (name) => { close(); input.value = ""; show(name); };
    const paint = () => {
      ul.replaceChildren(...items.map((s, i) => el("li", { role: "option", "aria-selected": String(i === active),
          onmousedown: (e) => { e.preventDefault(); pick(s.sponsor); } },
        el("span", { text: s.sponsor }), el("span", { class: "n", text: `${num(s.trials)} trials · ${kindOf(s.sponsor_class)}` }))));
      if (!items.length) ul.appendChild(el("li", { class: "empty", text: "No sponsor with active Phase 1–3 trials matches." }));
      ul.hidden = false;
      input.setAttribute("aria-expanded", "true");
    };
    input.addEventListener("input", () => {
      clearTimeout(timer);
      const q = input.value.trim();
      if (q.length < 2) { close(); return; }
      timer = setTimeout(async () => {
        try { items = await getJSON(`/api/sponsors?q=${encodeURIComponent(q)}`); } catch { items = []; }
        active = -1;
        paint();
      }, 200);
    });
    input.addEventListener("keydown", (e) => {
      if (ul.hidden) return;
      if (e.key === "ArrowDown") { active = Math.min(items.length - 1, active + 1); paint(); e.preventDefault(); }
      else if (e.key === "ArrowUp") { active = Math.max(0, active - 1); paint(); e.preventDefault(); }
      else if (e.key === "Enter" && items.length) { pick(items[Math.max(active, 0)].sponsor); e.preventDefault(); }
      else if (e.key === "Escape") close();
    });
    input.addEventListener("blur", () => setTimeout(close, 150));
  }

  async function init() {
    if (!$("pipelines")) return;
    wireSearch();
    $("pl-more").addEventListener("click", () => { PL.all = !PL.all; render(); });
    let top = [];
    try { top = await getJSON("/api/sponsors"); } catch { return; }
    const chips = $("pl-chips");
    for (const s of top) {
      chips.appendChild(el("button", { type: "button", class: "chip", "data-name": s.sponsor, "aria-pressed": "false",
                                       onclick: () => show(s.sponsor) },
        s.sponsor, el("span", { class: "n", text: num(s.trials) })));
    }
    PL.default = top.length ? top[0].sponsor : null;
    const asked = new URLSearchParams(location.search).get("company");
    if (asked) show(asked, true);
    else if (PL.default) show(PL.default);
    else $("pl-head").replaceChildren(el("p", { class: "empty", text: "Company pipelines appear after the first trial download." }));
  }

  init();
  return { show };
})();
