/* Biotech Pipeline Radar */
"use strict";

const $ = (id) => document.getElementById(id);
const { num, compact } = Viz;
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
// heat-strip columns: [field, full name, short header]
const COLUMNS = [["p_early1", "Early Phase 1", "Early 1"], ["p1", "Phase 1", "1"], ["p1_2", "Phase 1/2", "1/2"],
                 ["p2", "Phase 2", "2"], ["p2_3", "Phase 2/3", "2/3"], ["p3", "Phase 3", "3"],
                 ["p4", "Phase 4 (already approved)", "4"], ["p_na", "No phase (devices, surgery, behavioral…)", "None"],
                 ["p_obs", "Observational study (no treatment tested)", "Obs."]];
const SCOPES = {
  pipeline: {
    cols: 6, noun: "trials", cap: "Active trials by phase",
    desc: "Each row is one disease. The cells show how many trials of new medicines are underway at each phase, from first-in-human safety studies on the left to large late-stage studies on the right. Select a disease to see who's testing what.",
  },
  treatments: {
    cols: 8, noun: "treatment trials", cap: "Active treatment trials by phase",
    desc: "Every trial that tests a treatment: new medicines by phase, plus Phase 4 studies of approved medicines and trials with no phase, such as devices, surgery and behavioral programs. Select a disease to see who's testing what.",
  },
  all: {
    cols: 9, noun: "studies", cap: "Active studies by phase and type",
    desc: "Every active study on ClinicalTrials.gov, including observational studies that follow patients without testing a treatment (the last column). Select a disease to see who's running them.",
  },
};
const METRICS = {
  active:   { head: () => `Active ${SCOPES[state.scope].noun}`, title: () => `the most active ${SCOPES[state.scope].noun}`, col: "active" },
  late:     { head: () => "Late-stage trials", title: () => "the most late-stage trials", col: "late" },
  new:      { head: () => "Registered this year", title: () => `the most ${SCOPES[state.scope].noun} registered in the past year`, col: "new_12m" },
  industry: { head: () => "Company-run", title: () => `the most company-run ${SCOPES[state.scope].noun}`, col: "industry" },
  patients: { head: () => "Patients planned", title: () => "the most patients being enrolled", col: "patients" },
};
const cols = () => COLUMNS.slice(0, SCOPES[state.scope].cols);
// Areas of medicine (names come from sources.CATEGORY_TERMS). The eight largest get a fixed
// color; the rest share a neutral one and always carry their name.
const CATS = [
  ["Cancer", "--k1"], ["Mental health", "--k2"], ["Immune system", "--k3"], ["Metabolism", "--k4"],
  ["Lungs", "--k5"], ["Infections", "--k6"], ["Brain and nerves", "--k7"], ["Heart and blood", "--k8"],
];
const NICE = {
  "Neoplasms": "Cancer, type not specified",
  "Prostatic Neoplasms": "Prostate Cancer",
  "Carcinoma, Non-Small-Cell Lung": "Non-Small-Cell Lung Cancer",
  "Carcinoma, Hepatocellular": "Liver Cancer (hepatocellular)",
  "Pulmonary Disease, Chronic Obstructive": "COPD",
  "Influenza, Human": "Influenza",
  "HIV Infections": "HIV",
  "Depressive Disorder, Major": "Major Depression",
  "Diabetes Mellitus, Type 2": "Type 2 Diabetes",
  "Diabetes Mellitus, Type 1": "Type 1 Diabetes",
  "Renal Insufficiency, Chronic": "Chronic Kidney Disease",
  "Non-alcoholic Fatty Liver Disease": "Fatty Liver Disease (NAFLD)",
};

const state = { scope: "pipeline", metric: "active", modality: "All", category: null, data: null, overview: null, open: null, trial: null, lastFocus: null };

/* ------------------------------------------------------------ helpers */
function esc(s) {
  return String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
}
function friendly(term) {
  if (!term) return "";
  if (NICE[term]) return NICE[term];
  const parts = term.split(", ");
  let name = parts.length > 1 ? [...parts.slice(1).reverse(), parts[0]].join(" ") : term;
  return name.replace(/\bNeoplasms\b/g, "Cancer");
}
function cat(name) {
  const hit = CATS.find(([n]) => n === name);
  return { short: name || "Other", color: hit ? `var(${hit[1]})` : "var(--k-other)" };
}
function shortDate(iso) {
  if (!iso) return "–";
  if (iso.length > 10) {            // a timestamp: show the day in the reader's own time zone
    const d = new Date(iso);
    if (!isNaN(d)) return `${MONTHS[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`;
  }
  const [y, m, d] = iso.slice(0, 10).split("-").map(Number);
  return `${MONTHS[m - 1]} ${d}, ${y}`;
}
function monthYear(iso) {
  if (!iso) return "–";
  const [y, m] = iso.split("-").map(Number);
  return `${MONTHS[m - 1]} ${y}`;
}
async function getJSON(url) {
  const res = await fetch(url);
  if (!res.ok) throw new Error(`${url} answered ${res.status}`);
  return res.json();
}
function sponsorKind(cls) {
  return { INDUSTRY: "Company", NIH: "NIH", FED: "Federal", NETWORK: "Research network", OTHER: "University or hospital" }[cls] || "";
}
function modalityLabel(m) { return m === "All" ? "all treatments" : m.toLowerCase(); }

/* ------------------------------------------------------------ URL state */
function readHash() {
  const p = new URLSearchParams(location.hash.slice(1));
  if (SCOPES[p.get("view")]) state.scope = p.get("view");
  if (METRICS[p.get("rank")]) state.metric = p.get("rank");
  if (p.get("type")) state.modality = p.get("type");
  if (p.get("area")) state.category = p.get("area");
  if (p.get("disease")) state.open = p.get("disease");
  const trial = (p.get("trial") || "").toUpperCase();
  return { disease: p.get("disease"), trial: /^NCT\d{8}$/.test(trial) ? trial : null };
}
function writeHash() {
  const p = new URLSearchParams();
  if (state.scope !== "pipeline") p.set("view", state.scope);
  if (state.metric !== "active") p.set("rank", state.metric);
  if (state.modality !== "All") p.set("type", state.modality);
  if (state.category) p.set("area", state.category);
  if (state.open) p.set("disease", state.open);
  if (state.trial) p.set("trial", state.trial);
  const h = p.toString();
  try { history.replaceState(null, "", h ? `#${h}` : location.pathname); } catch (e) { /* ignore */ }
}

/* ------------------------------------------------------------ headline */
function renderHeadline(o) {
  const h = o.headline || {};
  if (!h.active_trials) {
    $("headline").textContent = "No trial data loaded yet.";
    $("headline-sub").textContent = "Run the loader to pull the latest trials from ClinicalTrials.gov (see the README).";
    return;
  }
  $("headline").textContent = `${num(h.all_active)} clinical studies are underway right now.`;
  $("headline-sub").textContent =
    `${num(h.active_trials)} of them are testing new medicines, across ${num(h.diseases)} diseases. ` +
    `${num(h.late_stage_active)} are in late-stage testing, usually the last step before a company asks the FDA ` +
    `for approval. Drug and biotech companies run ${h.industry_pct ?? "–"}% of the new-medicine trials.`;
  const r = o.last_run;
  $("freshness").textContent = r ? `Updated ${shortDate(r.finished_at || r.started_at)} from ClinicalTrials.gov and the FDA.` : "";
  $("run-info").textContent = r
    ? `Last update: run ${r.id}, ${r.status}, ${num(r.rows_written)} records${r.message ? ". " + r.message : "."}` : "";
}

/* ------------------------------------------------------------ explorer */
async function loadExplorer() {
  $("board").classList.add("loading");          // keep the old rows visible while loading
  const qs = new URLSearchParams({ metric: state.metric, modality: state.modality, scope: state.scope });
  if (state.category) qs.set("category", state.category);
  try {
    state.data = await getJSON(`/api/explorer?${qs}`);
    renderExplorer();
  } catch (e) {
    $("board-body").innerHTML = `<p class="board-empty">The rankings didn't load (${esc(e.message)}). Check that the web service is running, then reload the page.</p>`;
  } finally {
    $("board").classList.remove("loading");
  }
  writeHash();
}

function renderControls() {
  document.querySelectorAll("#metric-seg button").forEach((b) =>
    b.setAttribute("aria-checked", String(b.dataset.metric === state.metric)));
  document.querySelectorAll("#scope-seg button").forEach((b) =>
    b.setAttribute("aria-checked", String(b.dataset.scope === state.scope)));
  const sc = SCOPES[state.scope];
  document.querySelector('#metric-seg [data-metric="active"]').textContent =
    `Active ${sc.noun}`;
  $("board").style.setProperty("--cols", sc.cols);
  $("board").classList.toggle("wide", sc.cols > 6);
  $("heat-cap").textContent = sc.cap;
  $("explorer-desc").textContent = sc.desc;
  const labels = $("heat-labels");
  labels.replaceChildren();
  cols().forEach(([, full, short], i) => {
    const sp = document.createElement("span");
    sp.textContent = short;
    sp.title = full;
    if (i === 6) sp.className = "first-extra";
    labels.appendChild(sp);
  });
  $("modality").value = state.modality;
}

function renderExplorer() {
  const d = state.data, m = METRICS[d.metric];
  const scope = [
    state.category ? cat(state.category).short.toLowerCase() : null,
    state.modality !== "All" ? `${modalityLabel(state.modality)} trials only` : null,
  ].filter(Boolean);
  $("explorer-title").textContent =
    `The ${d.rows.length || 50} diseases with ${m.title()}` + (scope.length ? `: ${scope.join(", ")}` : "");
  $("metric-head").textContent = m.head();
  renderModalities();
  renderControls();

  // chips double as the category legend
  const chips = $("chips");
  chips.replaceChildren();
  const all = document.createElement("button");
  all.type = "button"; all.className = "chip"; all.textContent = "All areas";
  all.setAttribute("aria-pressed", String(!state.category));
  all.addEventListener("click", () => { state.category = null; loadExplorer(); });
  chips.appendChild(all);
  for (const c of d.categories.slice(0, 14)) {
    const info = cat(c.category);
    const b = document.createElement("button");
    b.type = "button"; b.className = "chip";
    b.setAttribute("aria-pressed", String(state.category === c.category));
    b.innerHTML = `<span class="dot" style="background:${info.color}"></span><span></span><span class="n"></span>`;
    b.children[1].textContent = info.short;
    b.children[2].textContent = num(c.diseases);
    b.title = `${c.category}: ${num(c.diseases)} diseases with 10 or more active trials`;
    b.addEventListener("click", () => { state.category = state.category === c.category ? null : c.category; loadExplorer(); });
    chips.appendChild(b);
  }

  const body = $("board-body");
  body.replaceChildren();
  const rows = d.rows;
  if (!rows.length) {
    body.innerHTML = `<p class="board-empty">No diseases match. Choose "All areas" or a different treatment type.</p>`;
    return;
  }
  const visible = rows.concat(d.pinned);
  const heatMax = Math.max(1, ...visible.flatMap((r) => cols().map(([k]) => Number(r[k]) || 0)));
  const metricMax = Math.max(1, ...rows.map((r) => Number(r[m.col]) || 0));
  rows.forEach((r, i) => body.appendChild(boardRow(r, i + 1, heatMax, metricMax, m)));

  const pinned = d.pinned.filter((p) => !rows.some((r) => r.mesh_id === p.mesh_id));
  if (pinned.length) {
    const div = document.createElement("div");
    div.className = "board-divider";
    div.innerHTML = `Pinned diseases <span>(always shown; change them on the admin page)</span>`;
    body.appendChild(div);
    pinned.forEach((r) => body.appendChild(boardRow(r, r.rank, heatMax, metricMax, m)));
  }

  // ramp legend
  const ramp = $("ramp");
  if (!ramp.childElementCount) for (let i = 1; i <= 7; i++) {
    const s = document.createElement("i");
    s.style.background = `var(--s${i})`;
    ramp.appendChild(s);
  }
}

function boardRow(r, rank, heatMax, metricMax, m) {
  const name = friendly(r.term), info = cat(r.category);
  const row = document.createElement("div");
  row.className = "board-row" + (state.open === r.mesh_id ? " is-open" : "");
  row.setAttribute("role", "row");
  row.tabIndex = 0;
  row.dataset.mesh = r.mesh_id;
  row.setAttribute("aria-label", `${name}, rank ${rank}, ${num(r[m.col])} ${m.head().toLowerCase()}. Open details.`);

  const rk = document.createElement("span");
  rk.className = "rank"; rk.setAttribute("role", "cell"); rk.textContent = rank;

  const nm = document.createElement("span");
  nm.className = "dname"; nm.setAttribute("role", "cell");
  nm.innerHTML = `<b></b><small><span class="dot" style="background:${info.color}"></span><span></span></small>`;
  nm.querySelector("b").textContent = name;
  nm.querySelector("small span:last-child").textContent = info.short;

  const heat = document.createElement("span");
  heat.className = "heat"; heat.setAttribute("role", "cell");
  cols().forEach(([k, label], i) => {
    const v = Number(r[k]) || 0;
    const c = document.createElement("span");
    c.className = "cell " + (v ? `l${Viz.heatLevel(v, heatMax)}` : "z") + (i === 6 ? " first-extra" : "");
    c.textContent = v ? compact(v) : "0";
    Viz.attachTip(c, `${num(v)} active ${k === "p_obs" ? "stud" + (v === 1 ? "y" : "ies") : "trial" + (v === 1 ? "" : "s")}`, label, name);
    heat.appendChild(c);
  });

  const met = document.createElement("span");
  met.className = "metric c-metric"; met.setAttribute("role", "cell");
  const share = Math.max(0, Number(r[m.col]) || 0) / metricMax;
  met.innerHTML = `<span class="fill" style="width:calc(${share} * (100% - 5em))"></span>
                   <span class="v" style="left:calc(${share} * (100% - 5em) + 8px)"></span>`;
  met.querySelector(".v").textContent = m.col === "patients" ? compact(r[m.col]) : num(r[m.col]);

  row.append(rk, nm, heat, met);
  const open = () => openDisease(r.mesh_id, row);
  row.addEventListener("click", open);
  row.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); open(); } });
  return row;
}

/* ------------------------------------------------------------ disease drawer */
async function openDisease(mesh, from) {
  state.lastFocus = from || document.activeElement;
  state.open = mesh;
  state.trial = null;
  $("drawer").classList.remove("wide");
  document.querySelectorAll("#board-body .board-row").forEach((r) => r.classList.toggle("is-open", r.dataset.mesh === mesh));
  const drawer = $("drawer"), inner = $("drawer-inner");
  if (drawer.hidden) {
    inner.innerHTML = `<p class="note">Loading…</p>`;
    $("scrim").hidden = false;
    drawer.hidden = false;
    drawer.classList.add("entering");
    requestAnimationFrame(() => requestAnimationFrame(() => drawer.classList.remove("entering")));
    document.body.style.overflow = "hidden";
  }
  writeHash();
  let d;
  try {
    d = await getJSON(`/api/condition/${encodeURIComponent(mesh)}?modality=${encodeURIComponent(state.modality)}&scope=${state.scope}`);
  } catch (e) {
    inner.innerHTML = `<div class="d-top"><p>This disease didn't load (${esc(e.message)}).</p><button class="close" type="button">Close</button></div>`;
    inner.querySelector(".close").addEventListener("click", closeDisease);
    return;
  }
  renderDisease(d);
}

function renderDisease(d) {
  const inner = $("drawer-inner"), info = cat(d.category), name = friendly(d.term);
  const filtered = d.modality_filter !== "All";
  inner.innerHTML = `
    <div class="d-top">
      <div class="d-cat"><span class="dot" style="background:${info.color}"></span><span>${esc(info.short)}</span></div>
      <button class="close" type="button">Close</button>
    </div>
    <h2 class="d-name" id="d-name">${esc(name)}</h2>
    <div class="d-mesh">Medical subject heading: ${esc(d.term)}</div>
    ${filtered ? `<div class="d-filter">Showing ${esc(modalityLabel(d.modality_filter))} only.
        <button type="button" data-clear>Show all treatments</button></div>` : ""}
    ${d.scope !== state.scope ? `<div class="d-filter">No ${esc(SCOPES[state.scope].noun)} for this disease, so every study is shown.</div>` : ""}
    <div class="d-stats">
      <div><b>${num(d.active)}</b><span>active ${esc(SCOPES[d.scope].noun)}</span></div>
      <div><b>${num(d.late)}</b><span>late-stage</span></div>
      <div><b>${num(d.new_12m)}</b><span>registered in the past year</span></div>
      <div><b>${d.active ? Math.round((100 * d.industry) / d.active) : 0}%</b><span>run by companies</span></div>
      <div><b>${compact(d.patients)}</b><span>patients planned</span></div>
    </div>
    <section class="d-sec find"><h3>Read about the trials</h3>
      <p class="note">Open any trial to see what it's testing and how the treatment works, who can join and where, and any results.</p>
      <div class="find-btns">
        <button type="button" class="find-btn" data-find="recruiting"><b>Find a trial to join</b><span>Recruiting now, near you</span></button>
        <button type="button" class="find-btn" data-find="results"><b>See results</b><span>Trials that posted outcomes</span></button>
        <button type="button" class="find-btn" data-find="active"><b>Browse all active trials</b><span>Filter by phase or drug</span></button>
      </div></section>
    <section class="d-sec"><h3>${d.scope === "all" ? "Active studies by phase and type" : "Active trials at each phase"}</h3><div class="hbars" id="d-phases"></div></section>
    ${filtered ? "" : `<section class="d-sec"><h3>Kinds of treatment being tested</h3><div class="hbars" id="d-mods"></div></section>`}
    <section class="d-sec"><h3>Who's running the trials</h3><p class="note">Select one to see its whole pipeline.</p><div class="hbars" id="d-sponsors"></div></section>
    <section class="d-sec"><h3>Closest to patients</h3>
      <p class="note">Late-stage trials still underway, soonest expected results first. "Overdue" means the
        expected date passed and the record hasn't been updated.</p><div id="d-finish"></div></section>
    <section class="d-sec"><h3>Newly registered trials</h3><div id="d-new"></div></section>
    <section class="d-sec"><h3>How trials ended in the last three years</h3>
      <p class="note">Stopping early isn't always bad news. It can mean a sponsor ran out of money or changed plans.</p>
      <div class="hbars" id="d-outcomes"></div></section>
    <section class="d-sec"><h3>Often tested together with</h3>
      <p class="note">Other diseases listed on the same active trials.</p><div class="related" id="d-related"></div></section>
    <section class="d-sec"><h3>Recent changes</h3><ul class="feed" id="d-events" style="columns:1"></ul></section>`;

  inner.querySelector(".close").addEventListener("click", closeDisease);
  const clear = inner.querySelector("[data-clear]");
  if (clear) clear.addEventListener("click", () => { setModality("All"); openDisease(d.mesh_id); });

  Viz.hbars($("d-phases"), COLUMNS.slice(0, SCOPES[d.scope].cols).map(([k, label]) => ({ label, value: Number(d[k]) || 0 })));
  if (!filtered) Viz.hbars($("d-mods"), d.modalities.map((x) => ({ label: x.modality, value: x.active, key: x.modality })), {
    onClick: (k) => { setModality(k); openDisease(d.mesh_id); }, empty: "No active trials.",
  });
  Viz.hbars($("d-sponsors"), d.sponsors.map((s) => ({
    key: s.sponsor, label: s.sponsor, value: s.trials, note: s.late ? `${s.late} late-stage` : "",
  })), { empty: "No active trials.", onClick: (name) => { closeDisease(); Pipelines.show(name, true); } });
  Viz.hbars($("d-outcomes"), d.outcomes.map((o) => ({ label: o.outcome, value: o.trials })),
    { alt: true, empty: "No trials ended in the last three years." });

  $("d-finish").innerHTML = d.finish_line.length ? d.finish_line.map((t) => {
    const days = t.primary_completion_date ? (Date.now() - new Date(t.primary_completion_date)) / 864e5 : 0;
    const overdue = days > 90, passed = days > 0;
    return `<div class="trial"><a href="${esc(t.link)}" data-nct="${esc(t.nct_id)}">${esc(t.acronym || t.title)}</a>
      ${overdue ? '<span class="badge warn">Overdue</span>' : ""}
      <div class="meta">${esc((t.interventions || []).filter((x) => !/placebo/i.test(x)).slice(0, 2).join(", "))}${t.interventions && t.interventions.length ? ". " : ""}
        ${esc(t.phase_name)}, ${esc(t.sponsor || "")}${t.sponsor_class ? ` (${esc(sponsorKind(t.sponsor_class))})` : ""}.
        ${num(t.enrollment)} patients. Main results ${passed ? "were expected" : "expected"} ${esc(monthYear(t.primary_completion_date))}.</div></div>`;
  }).join("") : `<p class="empty">No late-stage trials are underway.</p>`;

  $("d-new").innerHTML = d.newest.length ? d.newest.map((t) => `
    <div class="trial"><a href="${esc(t.link)}" data-nct="${esc(t.nct_id)}">${esc(t.acronym || t.title)}</a>
      <div class="meta">${esc(t.phase_name)}${t.modality === "Observational study" ? "" : ", " + esc(t.modality.toLowerCase())}, ${esc(t.sponsor || "")}. Posted ${esc(shortDate(t.first_posted))}.</div></div>`).join("")
    : `<p class="empty">None yet.</p>`;

  const rel = $("d-related");
  if (!d.related.length) rel.innerHTML = `<p class="empty">None.</p>`;
  for (const r of d.related) {
    const b = document.createElement("button");
    b.type = "button";
    b.textContent = friendly(r.term);
    const n = document.createElement("span");
    n.className = "n"; n.textContent = num(r.shared);
    b.appendChild(n);
    b.title = `${num(r.shared)} active trials list both`;
    b.addEventListener("click", () => openDisease(r.mesh_id));
    rel.appendChild(b);
  }
  $("d-events").innerHTML = d.events.length ? d.events.map(eventHTML).join("")
    : `<li class="note">No notable changes recorded yet.</li>`;
  inner.querySelectorAll("[data-find]").forEach((b) => b.addEventListener("click", () =>
    Trials.openList({ mesh: d.mesh_id, term: d.term, status: b.dataset.find }, b)));
  inner.querySelectorAll("a[data-nct]").forEach((a) => a.addEventListener("click", (e) => {
    if (e.metaKey || e.ctrlKey || e.shiftKey) return;        // let people open the official page in a new tab
    e.preventDefault();
    Trials.openTrial(a.dataset.nct, { kind: "disease" }, a);
  }));
  inner.querySelector(".close").focus();
  $("drawer").scrollTop = 0;
}

function closeDisease() {
  $("drawer").hidden = true;
  $("drawer").classList.remove("wide");
  $("scrim").hidden = true;
  document.body.style.overflow = "";
  state.open = null;
  state.trial = null;
  document.querySelectorAll("#board-body .board-row.is-open").forEach((r) => r.classList.remove("is-open"));
  writeHash();
  if (state.lastFocus && document.contains(state.lastFocus)) state.lastFocus.focus();
}

/* ------------------------------------------------------------ search */
function initSearch() {
  const input = $("search"), list = $("search-results");
  let timer, items = [], active = -1;
  const close = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); active = -1; };
  const choose = (i) => {
    const it = items[i]; if (!it) return;
    const q = input.value.trim();
    close(); input.value = "";
    if (it.kind === "trial") Trials.openTrial(it.nct, null, input);
    else if (it.kind === "trials") Trials.openList({ q, status: "active" }, input);
    else openDisease(it.mesh_id, input);
  };
  const paint = () => [...list.children].forEach((li, i) => li.setAttribute("aria-selected", String(i === active)));
  input.addEventListener("input", () => {
    clearTimeout(timer);
    const q = input.value.trim();
    if (q.length < 2) return close();
    timer = setTimeout(async () => {
      const nct = q.toUpperCase().replace(/\s/g, "");
      items = /^NCT\d{8}$/.test(nct) ? [{ kind: "trial", nct }]
        : (await getJSON(`/api/search?q=${encodeURIComponent(q)}&scope=${state.scope}`).catch(() => []))
            .slice(0, 8).concat([{ kind: "trials" }]);
      list.replaceChildren();
      items.forEach((it, i) => {
        const li = document.createElement("li");
        li.setAttribute("role", "option");
        li.innerHTML = `<span></span><span class="n"></span>`;
        if (it.kind === "trial") { li.firstChild.textContent = `Open trial ${it.nct}`; li.classList.add("alt"); }
        else if (it.kind === "trials") { li.firstChild.textContent = `Trials testing or mentioning “${q}”`; li.lastChild.textContent = "drugs, sponsors"; li.classList.add("alt"); }
        else { li.firstChild.textContent = friendly(it.term); li.lastChild.textContent = `${num(it.active)} active`; }
        li.addEventListener("mousedown", (e) => { e.preventDefault(); choose(i); });
        list.appendChild(li);
      });
      list.hidden = false;
      input.setAttribute("aria-expanded", "true");
    }, 180);
  });
  input.addEventListener("keydown", (e) => {
    if (list.hidden) return;
    if (e.key === "ArrowDown") { active = Math.min(items.length - 1, active + 1); paint(); e.preventDefault(); }
    if (e.key === "ArrowUp") { active = Math.max(0, active - 1); paint(); e.preventDefault(); }
    if (e.key === "Enter") { choose(active < 0 ? 0 : active); e.preventDefault(); }
    if (e.key === "Escape") close();
  });
  input.addEventListener("blur", () => setTimeout(close, 120));
}

/* ------------------------------------------------------------ treatments, supply, feed */
function setModality(m) {
  state.modality = m;
  renderControls();
  renderModalities();
  loadExplorer();
}

function renderModalities() {
  if (!state.data) return;
  Viz.hbars($("modality-bars"), state.data.modalities.map((x) => ({
    label: x.modality, value: x.trials, key: x.modality, note: x.late ? `${num(x.late)} late-stage` : "",
  })), {
    onClick: (k) => { setModality(state.modality === k ? "All" : k); $("explorer").scrollIntoView({ behavior: "smooth" }); },
    pressed: (k) => k === state.modality,
  });
}

function renderSupply(o) {
  Viz.hbars($("short-cats"), o.shortage_categories.map((c) => ({ label: c.category, value: c.drugs })),
    { empty: "No shortage data loaded yet." });
  Viz.hbars($("short-reasons"), o.shortage_reasons.map((r) => ({ label: r.reason, value: r.drugs })),
    { empty: "No shortage data loaded yet." });
  $("tbl-shortages").innerHTML = o.shortages.length ? `
    <thead><tr><th>Drug</th><th>Used for</th><th>Reason</th><th class="num">On the list since</th></tr></thead>
    <tbody>${o.shortages.map((s) => `<tr><td><strong>${esc(s.generic_name)}</strong></td>
      <td>${esc((s.categories || []).join(", "))}</td><td>${esc(s.reason || "")}</td>
      <td class="num">${esc(shortDate(s.first_posted))}</td></tr>`).join("")}</tbody>`
    : `<tbody><tr><td class="empty">No shortage data loaded yet.</td></tr></tbody>`;

  const m = o.recalls_monthly;
  const thisMonth = new Date().toISOString().slice(0, 7);
  Viz.columns($("chart-recalls"), {
    labels: m.map((r) => (r.month.slice(5, 7) === "01" ? r.month.slice(0, 4) : "")),
    values: m.map((r) => Number(r.total)),
    faded: m.map((r) => r.month.slice(0, 7) === thisMonth),
    tooltips: m.map((r) => [`${num(r.total)} recalls`, monthYear(r.month) + (r.month.slice(0, 7) === thisMonth ? " (so far)" : ""),
      `Class I ${r.class1}, Class II ${r.class2}, Class III ${r.class3}`]),
    aria: "Drug recalls per month",
  });
  $("tbl-class1").innerHTML = o.recent_class1.length ? `
    <thead><tr><th>Date</th><th>Product</th><th>Why</th><th>Company</th></tr></thead>
    <tbody>${o.recent_class1.map((r) => `<tr><td class="nowrap">${esc(shortDate(r.report_date))}</td>
      <td>${esc((r.product_description || "").slice(0, 110))}</td><td>${esc((r.reason || "").slice(0, 150))}</td>
      <td>${esc(r.firm || "")}</td></tr>`).join("")}</tbody>`
    : `<tbody><tr><td class="empty">No Class I recalls in the loaded period.</td></tr></tbody>`;
}

const KIND = {
  new_trial: ["New trial", ""], phase_change: ["Advanced", "up"], results_posted: ["Results", ""],
  shortage_new: ["Shortage", "bad"], shortage_resolved: ["Back in stock", "up"], recall_class1: ["Class I recall", "bad"],
};
function eventHTML(e) {
  let [label, cls] = KIND[e.kind] || ["Status", ""];
  if (e.kind === "status_change") {
    label = e.new_value === "Completed" ? "Finished" : "Stopped";
    cls = e.new_value === "Completed" ? "" : "bad";
  }
  // the tag already says what happened, so drop the same words from the title
  let text = e.title.replace(/^(Class I recall|Shortage over|Shortage): /, "");
  if (e.kind === "status_change") text = text.replace(/: [^:]+$/, "");
  const title = e.link ? `<a href="${esc(e.link)}" target="_blank" rel="noopener">${esc(text)}</a>` : esc(text);
  const where = e.disease ? `${esc(friendly(e.disease))}. ` : "";
  const extra = e.kind === "status_change" ? `Was ${esc(e.old_value)}.` : (e.kind === "phase_change" ? "" : esc(e.new_value || ""));
  return `<li><span class="kind ${cls}">${label}</span>${title}<div class="meta">${esc(shortDate(e.created_at))}. ${where}${extra}</div></li>`;
}

/* ------------------------------------------------------------ start */
/* ------------------------------------------------------------ how it works */
const PIPES = {
  daily: [
    { name: "Public data", tag: "ClinicalTrials.gov, openFDA",
      what: "ClinicalTrials.gov, run by the National Library of Medicine, lists every registered study. openFDA publishes drug shortages and recalls. Both are free public APIs.",
      tech: "Public REST APIs" },
    { name: "Morning download", tag: "Every day",
      what: "A scheduler reads every active study, plus studies that ended in the last few years, and the FDA's shortage and recall lists. If the server was off at the scheduled time, it catches up as soon as it's back.",
      tech: "Python, requests",
      fact: (o) => o && o.last_run ? `Last run finished ${shortDate(o.last_run.finished_at || o.last_run.started_at)} and wrote ${num(o.last_run.rows_written)} records.` : "" },
    { name: "Database", tag: "Keeps everything",
      what: "PostgreSQL stores each study with its phase, sponsor and diseases. Every disease is placed in an area of medicine using the National Library of Medicine's disease hierarchy. Triggers log notable moves, like a trial advancing to Phase 3, which feed \"What changed.\"",
      tech: "PostgreSQL: triggers, views",
      fact: (o) => o && o.headline && o.headline.all_active ? `Holding ${num(o.headline.all_active)} active studies across ${num(o.headline.diseases)} diseases.` : "" },
    { name: "API", tag: "Answers the page",
      what: "A small web app ranks diseases, builds company pipelines and answers searches, each with its own request, so the page fills in piece by piece.",
      tech: "Flask and gunicorn in Docker, on an Azure server, with HTTPS from Caddy" },
    { name: "This page", tag: "What you see",
      what: "The heat strips, pipeline charts and bar lists are drawn with hand-written code, with no chart library or framework.",
      tech: "JavaScript, HTML and SVG" },
  ],
  live: [
    { name: "You open a trial", tag: "From any list",
      what: "You select a trial from a disease, a company pipeline or a search. The morning download keeps only the fields the rankings need, so the full record is fetched now.",
      tech: "JavaScript" },
    { name: "API", tag: "Checks first",
      what: "If someone opened this trial in the last three days and its record hasn't changed since, the saved copy comes back right away.",
      tech: "Flask" },
    { name: "Full record", tag: "Live from ClinicalTrials.gov",
      what: "Otherwise it downloads the trial's full record: who can join, where it runs, how it's designed and any posted results. Approved drugs also get the FDA's own label, explaining how they work.",
      tech: "ClinicalTrials.gov and openFDA APIs" },
    { name: "Plain English", tag: "Explains the results",
      what: "Posted results are turned into sentences by fixed rules: what was measured, what each group got, and whether the difference passed the trial's own statistical test. No guessing and no AI. If the record can't support a conclusion, the page says so.",
      tech: "Python, tested on saved trial records" },
    { name: "Saved and shown", tag: "Back to you",
      what: "The result is saved for the next visitor and shown as a trial page you can link to.",
      tech: "PostgreSQL (JSON)" },
  ],
};

const HOW = { route: "daily", pick: 0, wired: false, o: null };
function renderHow(o) {
  const pipe = $("pipe"), detail = $("pipe-detail");
  if (!pipe) return;
  if (o) HOW.o = o;
  const steps = PIPES[HOW.route];
  pipe.dataset.route = HOW.route;
  pipe.replaceChildren(...steps.map((s, i) => {
    const li = document.createElement("li");
    const b = document.createElement("button");
    b.type = "button"; b.className = "pipe-step"; b.setAttribute("aria-pressed", String(i === HOW.pick));
    b.innerHTML = `<span class="pipe-n">${i + 1}</span><b>${esc(s.name)}</b><small>${esc(s.tag)}</small>`;
    b.addEventListener("click", () => { HOW.pick = i; renderHow(); pipe.querySelectorAll("button")[i].focus(); });
    li.appendChild(b);
    return li;
  }));
  const s = steps[HOW.pick];
  const fact = s.fact ? s.fact(HOW.o) : "";
  detail.innerHTML = `<h3>${HOW.pick + 1}. ${esc(s.name)}</h3><p>${esc(s.what)}</p>` +
    (fact ? `<p class="pipe-fact">${esc(fact)}</p>` : "") +
    `<p class="note"><b>Built with:</b> ${esc(s.tech)}</p>`;
  if (!HOW.wired) {
    HOW.wired = true;
    $("how-route").querySelectorAll("button").forEach((b) => b.addEventListener("click", () => {
      HOW.route = b.dataset.v; HOW.pick = 0;
      $("how-route").querySelectorAll("button").forEach((x) => x.setAttribute("aria-checked", String(x === b)));
      renderHow();
    }));
  }
  const h = HOW.o && HOW.o.headline, r = HOW.o && HOW.o.last_run;
  if (h && h.all_active && r) {
    $("stand-now").textContent = `Live, updating every morning from ClinicalTrials.gov and openFDA: ${num(h.all_active)} ` +
      `active studies as of ${shortDate(r.finished_at || r.started_at)}. Any trial opens as a plain-English page.`;
  }
}

async function main() {
  const want = readHash();
  Story.init();
  renderHow(null);
  initSearch();
  document.querySelectorAll("#metric-seg button").forEach((b) => b.addEventListener("click", () => {
    state.metric = b.dataset.metric;
    loadExplorer();
  }));
  // arrow keys move between the rank options, like a radio group
  $("metric-seg").addEventListener("keydown", (e) => {
    if (!["ArrowRight", "ArrowLeft"].includes(e.key)) return;
    const keys = Object.keys(METRICS);
    const i = (keys.indexOf(state.metric) + (e.key === "ArrowRight" ? 1 : keys.length - 1)) % keys.length;
    state.metric = keys[i];
    loadExplorer();
    document.querySelector(`#metric-seg [data-metric="${state.metric}"]`).focus();
  });
  document.querySelectorAll("#scope-seg button").forEach((b) => b.addEventListener("click", () => {
    state.scope = b.dataset.scope;
    loadExplorer();
  }));
  $("scope-seg").addEventListener("keydown", (e) => {
    if (!["ArrowRight", "ArrowLeft"].includes(e.key)) return;
    const keys = Object.keys(SCOPES);
    const i = (keys.indexOf(state.scope) + (e.key === "ArrowRight" ? 1 : keys.length - 1)) % keys.length;
    state.scope = keys[i];
    loadExplorer();
    document.querySelector(`#scope-seg [data-scope="${state.scope}"]`).focus();
  });
  $("modality").addEventListener("change", (e) => setModality(e.target.value));
  $("scrim").addEventListener("click", closeDisease);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape" && !$("drawer").hidden) closeDisease(); });

  try {
    state.overview = await getJSON("/api/overview");
  } catch (e) {
    $("headline").textContent = "The dashboard couldn't reach its database.";
    $("headline-sub").textContent = `${e.message}. Check that the web service is running, then reload.`;
    return;
  }
  const sel = $("modality");
  for (const m of state.overview.modality_list) {
    const o = document.createElement("option");
    o.value = m; o.textContent = m;
    sel.appendChild(o);
  }
  if (![...sel.options].some((o) => o.value === state.modality)) state.modality = "All";
  renderHeadline(state.overview);
  renderHow(state.overview);
  renderSupply(state.overview);
  $("events").innerHTML = state.overview.events.length ? state.overview.events.map(eventHTML).join("")
    : `<li class="note">Nothing yet. Changes appear here from the second daily update on.</li>`;
  await loadExplorer();
  if (want.trial) Trials.openTrial(want.trial, want.disease ? { kind: "disease" } : null);
  else if (want.disease) openDisease(want.disease);

  let t;
  window.addEventListener("resize", () => { clearTimeout(t); t = setTimeout(() => renderSupply(state.overview), 200); });
}

main();
