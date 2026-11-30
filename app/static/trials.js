/* Biotech Pipeline Radar: trial lists and trial pages, shown in the side panel.
   Uses helpers from app.js ($, esc, num, shortDate, monthYear, friendly, sponsorKind, getJSON, state,
   writeHash, openDisease, closeDisease), which are global by the time anything here runs. */
"use strict";

const Trials = (() => {
  const STATUS_TABS = [
    ["recruiting", "Recruiting now"], ["active", "All active"], ["results", "With results"], ["all", "Everything"],
  ];
  const PHASES = [
    ["any", "Any phase"], ["late", "Late stage (Phase 2/3 and 3)"], ["mid", "Phase 2"],
    ["early", "Early (Phase 1)"], ["approved", "Already approved (Phase 4)"],
  ];
  const STATE_KEY = "bpr-us-state";
  const savedState = () => { try { return localStorage.getItem(STATE_KEY) || ""; } catch (e) { return ""; } };
  const saveState = (s) => { try { s ? localStorage.setItem(STATE_KEY, s) : localStorage.removeItem(STATE_KEY); } catch (e) { /* private mode */ } };

  let list = null;          // the list being shown: {mesh, term, q, status, phase, state, page, data}
  let seq = 0;              // ignore answers to requests that a newer click replaced

  /* ---------------------------------------------------------- panel plumbing */
  function panel(wide) {
    const drawer = $("drawer"), inner = $("drawer-inner");
    if (drawer.hidden) {
      $("scrim").hidden = false;
      drawer.hidden = false;
      drawer.classList.add("entering");
      requestAnimationFrame(() => requestAnimationFrame(() => drawer.classList.remove("entering")));
      document.body.style.overflow = "hidden";
    }
    drawer.classList.toggle("wide", !!wide);
    return inner;
  }
  function top(backLabel, onBack) {
    return `<div class="d-top">
      ${backLabel ? `<button class="back" type="button" data-back>← ${esc(backLabel)}</button>` : "<span></span>"}
      <button class="close" type="button" data-close>Close</button></div>`;
  }
  function wireTop(inner, onBack) {
    inner.querySelector("[data-close]").addEventListener("click", closeDisease);
    const b = inner.querySelector("[data-back]");
    if (b && onBack) b.addEventListener("click", onBack);
  }
  const statusBadge = (code, label) => {
    const cls = code === "RECRUITING" ? "ok" : (["TERMINATED", "WITHDRAWN", "SUSPENDED"].includes(code) ? "warn" : "");
    return `<span class="badge ${cls}">${esc(label || code)}</span>`;
  };
  const pctText = (x) => (x == null ? "–" : `${Math.round(x)}%`);

  /* ---------------------------------------------------------- the list */
  function openList(opts, from) {
    list = Object.assign({ status: "recruiting", phase: "any", state: savedState(), page: 1 }, opts);
    state.trial = null;
    loadList(from);
  }

  async function loadList(from, append) {
    const inner = panel(false), my = ++seq;
    if (!append) {
      inner.innerHTML = top(list.mesh ? `Back to ${friendly(list.term) || "the disease"}` : "", null) +
        `<p class="note">Loading trials…</p>`;
      wireTop(inner, () => openDisease(list.mesh));
    }
    const p = new URLSearchParams({ status: list.status, phase: list.phase, page: list.page });
    if (list.mesh) p.set("mesh", list.mesh);
    if (list.q) p.set("q", list.q);
    if (list.state) p.set("state", list.state);
    let d;
    try {
      d = await getJSON(`/api/trials?${p}`);
    } catch (e) {
      if (my === seq) inner.querySelector(".note").textContent = `The trials didn't load (${e.message}).`;
      return;
    }
    if (my !== seq) return;
    if (append) {
      list.data.trials = list.data.trials.concat(d.trials);
      list.data.page = d.page;
      inner.querySelector("#t-list").insertAdjacentHTML("beforeend", d.trials.map(rowHTML).join(""));
      wireRows(inner);
      moreButton(inner);
      return;
    }
    list.data = d;
    renderList(inner, from);
  }

  function rowHTML(t) {
    const drugs = (t.interventions || []).filter((x) => !/placebo|sham/i.test(x)).slice(0, 3).join(", ");
    const bits = [esc(t.phase_name)];
    if (t.sponsor) bits.push(esc(t.sponsor) + (t.sponsor_class ? ` (${esc(sponsorKind(t.sponsor_class))})` : ""));
    if (t.enrollment) bits.push(`${num(t.enrollment)} people`);
    if (t.n_states) bits.push(`Sites in ${t.n_states} US state${t.n_states === 1 ? "" : "s"}`);
    return `<li><button type="button" class="t-row" data-nct="${esc(t.nct_id)}">
      <span class="t-badges">${statusBadge(t.status, t.status_label)}${t.has_results ? '<span class="badge res">Results posted</span>' : ""}</span>
      <span class="t-title">${esc(t.acronym ? `${t.acronym}: ${t.title}` : t.title)}</span>
      ${drugs ? `<span class="t-drugs">Testing ${esc(drugs)}</span>` : ""}
      <span class="meta">${bits.join(". ")}.</span></button></li>`;
  }

  function wireRows(inner) {
    inner.querySelectorAll(".t-row:not([data-wired])").forEach((b) => {
      b.dataset.wired = "1";
      b.addEventListener("click", () => openTrial(b.dataset.nct, { kind: "list" }, b));
    });
  }

  function moreButton(inner) {
    const d = list.data, slot = inner.querySelector("#t-more");
    const shown = d.trials.length;
    slot.innerHTML = shown < d.total
      ? `<button type="button" class="more">Show ${Math.min(d.per_page, d.total - shown)} more of ${num(d.total - shown)}</button>` : "";
    const b = slot.querySelector("button");
    if (b) b.addEventListener("click", () => { list.page += 1; loadList(null, true); });
  }

  function renderList(inner, from) {
    const d = list.data;
    const name = list.mesh ? friendly(list.term) : `“${list.q}”`;
    const what = { recruiting: "recruiting now", active: "active", results: "with posted results", all: "in total" }[list.status];
    const where = list.state ? ` with a site in ${list.state}` : "";
    inner.innerHTML = top(list.mesh ? `Back to ${friendly(list.term)}` : "", null) + `
      <h2 class="d-name" id="d-name">${list.mesh ? `Trials for ${esc(name)}` : `Trials matching ${esc(name)}`}</h2>
      <p class="note">Every study on ClinicalTrials.gov that lists ${list.mesh ? "this disease" : "this word in its title, sponsor or treatments"}.
        Open one to read what it's testing, who can join and any results.</p>
      <div class="t-filters">
        <div class="seg" role="radiogroup" aria-label="Which trials">${STATUS_TABS.map(([k, l]) =>
          `<button type="button" role="radio" aria-checked="${k === list.status}" data-status="${k}">${l}</button>`).join("")}</div>
        <div class="t-selects">
          <label>Near <select id="t-state"><option value="">Anywhere</option>${d.states.map((s) =>
            `<option value="${esc(s.state)}" ${s.state === list.state ? "selected" : ""}>${esc(s.state)} (${num(s.trials)})</option>`).join("")}
            ${list.state && !d.states.some((s) => s.state === list.state) ? `<option selected value="${esc(list.state)}">${esc(list.state)} (0)</option>` : ""}</select></label>
          <label>Phase <select id="t-phase">${PHASES.map(([k, l]) =>
            `<option value="${k}" ${k === list.phase ? "selected" : ""}>${l}</option>`).join("")}</select></label>
        </div>
        ${list.mesh ? `<label class="t-find">Narrow by drug, sponsor or keyword
          <input id="t-q" type="search" value="${esc(list.q || "")}" placeholder="e.g. pembrolizumab, Pfizer, CAR-T" autocomplete="off"></label>` : ""}
      </div>
      <p class="t-count" role="status">${num(d.total)} trial${d.total === 1 ? "" : "s"} ${what}${esc(where)}.
        ${list.status === "recruiting" && list.state ? "Sites listed as recruiting or about to start." : ""}</p>
      ${d.total ? "" : `<p class="empty">${list.state ? `None in ${esc(list.state)}. Try “Anywhere” or another status.` : "None match. Try another status or phase."}</p>`}
      <ul class="t-list" id="t-list">${d.trials.map(rowHTML).join("")}</ul>
      <div id="t-more"></div>
      <p class="note">Recruiting status and sites come from each trial's record, which sponsors update themselves.
        Always confirm with the study team.</p>`;
    wireTop(inner, () => openDisease(list.mesh));
    inner.querySelectorAll("[data-status]").forEach((b) => b.addEventListener("click", () => {
      list.status = b.dataset.status; list.page = 1; loadList();
    }));
    inner.querySelector("#t-state").addEventListener("change", (e) => {
      list.state = e.target.value; saveState(list.state); list.page = 1; loadList();
    });
    inner.querySelector("#t-phase").addEventListener("change", (e) => { list.phase = e.target.value; list.page = 1; loadList(); });
    const q = inner.querySelector("#t-q");
    if (q) {
      let timer;
      q.addEventListener("input", () => {
        clearTimeout(timer);
        timer = setTimeout(() => { list.q = q.value.trim(); list.page = 1; loadList().then(() => {
          const again = $("t-q"); if (again) { again.focus(); again.setSelectionRange(again.value.length, again.value.length); }
        }); }, 350);
      });
    }
    wireRows(inner);
    moreButton(inner);
    $("drawer").scrollTop = 0;
    const focusTo = from && from.matches && from.matches("[data-status]") ? inner.querySelector(`[data-status="${list.status}"]`) : inner.querySelector("[data-back], [data-close]");
    if (focusTo) focusTo.focus();
  }

  /* ---------------------------------------------------------- one trial */
  async function openTrial(nct, back, from) {
    state.trial = nct;
    state.trialBack = back || null;
    writeHash();
    const inner = panel(true), my = ++seq;
    const backLabel = back && back.kind === "list" && list ? "Back to the list"
      : (state.open ? "Back to the disease" : "");
    const goBack = () => {
      state.trial = null;
      if (back && back.kind === "list" && list) { renderList(panel(false)); writeHash(); }
      else if (state.open) openDisease(state.open);
      else closeDisease();
    };
    inner.innerHTML = top(backLabel) + `<p class="note">Loading the full trial record from ClinicalTrials.gov…</p>`;
    wireTop(inner, goBack);
    let t;
    try {
      const res = await fetch(`/api/trial/${encodeURIComponent(nct)}`);
      t = await res.json().catch(() => ({}));
      if (!res.ok) throw new Error(t.error || (res.status === 404 ? "There's no trial with that number." : `the server answered ${res.status}`));
    } catch (e) {
      if (my === seq) inner.querySelector(".note").textContent = `This trial didn't load: ${e.message}`;
      return;
    }
    if (my !== seq) return;
    renderTrial(inner, t, backLabel, goBack);
  }

  function dateText(d, future = "expected", past = "") {
    if (!d || !d.date) return "not given";
    const s = monthYear(d.date);
    return d.estimated ? `${s} (${future})` : (past ? `${s} (${past})` : s);
  }

  function renderTrial(inner, t, backLabel, goBack) {
    const near = list && list.state ? list.state : savedState();
    const meds = t.interventions.filter((i) => !i.is_placebo);
    const facts = [
      [t.enrollment ? num(t.enrollment) : "–", t.enrollment_estimated ? "people planned" : "people enrolled"],
      [dateText(t.dates.start, "planned"), "started"],
      [dateText(t.dates.primary_completion, "expected"), "main results"],
      [t.dates.last_update ? shortDate(t.dates.last_update.date) : "–", "record last updated"],
    ];
    const sections = [["t-what", "In plain terms"], ["t-tx", "The treatment"], ["t-join", "Who can join"],
                      ["t-where", "Where"], ["t-how", "How it works"], ["t-res", t.has_results ? "Results" : "Results (none yet)"]];
    inner.innerHTML = top(backLabel) + `
      <div class="t-head">
        <div class="t-badges">${statusBadge(t.status, t.status_label)}${t.phase_name ? `<span class="badge">${esc(t.phase_name)}</span>` : ""}
          ${t.has_results ? '<span class="badge res">Results posted</span>' : ""}${t.stale ? '<span class="badge">Saved copy</span>' : ""}</div>
        <h2 class="d-name" id="d-name">${esc(t.acronym ? `${t.acronym}: ${t.title}` : t.title)}</h2>
        <p class="t-sponsor">${t.sponsor ? `Run by ${esc(t.sponsor)}${t.sponsor_class ? ` (${esc(sponsorKind(t.sponsor_class))})` : ""}${t.collaborators.length ? ` with ${esc(t.collaborators.join(", "))}` : ""}. ` : ""}<a href="${esc(t.link)}" target="_blank" rel="noopener">${esc(t.nct_id)} on ClinicalTrials.gov</a></p>
      </div>
      <div class="d-stats t-facts">${facts.map(([b, s]) => `<div><b>${esc(b)}</b><span>${esc(s)}</span></div>`).join("")}</div>
      <nav class="t-jump" aria-label="Sections">${sections.map(([id, l]) => `<a href="#${id}" data-jump="${id}">${esc(l)}</a>`).join("")}</nav>

      <section class="d-sec" id="t-what"><h3>In plain terms</h3>
        ${t.phase_meaning ? `<p class="t-phase"><b>${esc(t.phase_name)}</b> is ${esc(t.phase_meaning)}.</p>` : ""}
        ${t.why_stopped ? `<p class="t-stopped"><b>Why it stopped:</b> ${esc(t.why_stopped)}</p>` : ""}
        ${paras(t.summary) || `<p class="empty">The sponsor didn't write a summary.</p>`}
        ${t.description ? `<details><summary>The sponsor's full description</summary>${paras(t.description)}</details>` : ""}
        ${t.conditions.length ? `<p class="note">Conditions listed: ${esc(t.conditions.join(", "))}.</p>` : ""}
      </section>

      <section class="d-sec" id="t-tx"><h3>The treatment and how it works</h3>
        ${meds.length ? meds.map(medHTML).join("") : `<p class="empty">No treatment listed.</p>`}
        ${t.arms.length ? `<h4>The groups in this trial</h4><ul class="t-arms">${t.arms.map((a) => `<li><b>${esc(a.label)}</b>
          ${a.type_label ? `<span class="badge">${esc(a.type_label)}</span>` : ""}
          ${a.interventions.length ? `<div class="meta">Gets: ${esc(a.interventions.join(", "))}</div>` : ""}
          ${a.description ? `<div class="meta">${esc(a.description)}</div>` : ""}</li>`).join("")}</ul>` : ""}
      </section>

      <section class="d-sec" id="t-join"><h3>Who can join</h3>${joinHTML(t)}</section>
      <section class="d-sec" id="t-where"><h3>Where</h3>${whereHTML(t, near)}</section>

      <section class="d-sec" id="t-how"><h3>How the trial works</h3>
        ${t.design.sentences.length ? `<ul class="plain">${t.design.sentences.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>` : ""}
        ${t.design.purpose ? `<p>The goal is to ${esc(t.design.purpose)}.</p>` : ""}
        ${t.primary_outcomes.length ? `<h4>What decides whether it worked</h4><ul class="t-out">${t.primary_outcomes.map(outHTML).join("")}</ul>` : ""}
        ${t.secondary_outcomes.length ? `<details><summary>Also measured (${t.secondary_outcomes.length})</summary>
          <ul class="t-out">${t.secondary_outcomes.map(outHTML).join("")}</ul></details>` : ""}
      </section>

      <section class="d-sec" id="t-res"><h3>Results</h3>${resultsHTML(t)}</section>

      <p class="note t-source">From ClinicalTrials.gov${t.fetched_at ? `, copied ${esc(shortDate(t.fetched_at))}` : ""}, and FDA drug labels.
        Sponsors write and update these records themselves. This page explains them in plain words; it isn't medical
        advice, and only the study team can say whether someone can join.</p>`;
    wireTop(inner, goBack);
    inner.querySelectorAll("[data-jump]").forEach((a) => a.addEventListener("click", (e) => {
      e.preventDefault();
      const el = inner.querySelector(`#${a.dataset.jump}`);
      if (el) { el.scrollIntoView({ behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" }); el.querySelector("h3").focus({ preventScroll: true }); }
    }));
    inner.querySelectorAll(".d-sec h3").forEach((h) => h.setAttribute("tabindex", "-1"));
    inner.querySelectorAll("[data-more]").forEach((b) => b.addEventListener("click", () => {
      b.closest(".crit").classList.add("all"); b.remove();
    }));
    $("drawer").scrollTop = 0;
    const f = inner.querySelector("[data-back], [data-close]");
    if (f) f.focus();
  }

  function paras(text) {
    return (text || "").split(/\n\s*\n/).filter((s) => s.trim()).map((s) => `<p>${esc(s.trim())}</p>`).join("");
  }

  function medHTML(i) {
    const L = i.label;
    const names = i.other_names.length ? ` <span class="meta">also called ${esc(i.other_names.join(", "))}</span>` : "";
    let how;
    if (L) {
      how = `<div class="label">
        ${L.drug_class.length ? `<p><b>Drug class:</b> ${esc(L.drug_class.join("; "))}${L.mechanism_classes.length ? `. Works as: ${esc(L.mechanism_classes.join("; ").toLowerCase())}` : ""}.</p>` : ""}
        ${L.mechanism ? `<p><b>How it works, from the FDA label:</b> ${esc(L.mechanism)}</p>` : ""}
        ${L.approved_for ? `<details><summary>What it's already FDA-approved for</summary><p>${esc(L.approved_for)}</p></details>` : ""}
        ${L.label_url ? `<p class="meta"><a href="${esc(L.label_url)}" target="_blank" rel="noopener">Full FDA label on DailyMed</a>${L.brand_names.length ? ` (sold as ${esc(L.brand_names.join(", "))})` : ""}</p>` : ""}
      </div>`;
    } else if (["DRUG", "BIOLOGICAL", "COMBINATION_PRODUCT"].includes(i.raw_type)) {
      how = `<p class="meta">We couldn't find an FDA drug label under this name. That often means it isn't approved in the US
        yet, though some approved medicines are listed under a different name. The trial summary above usually says how it's meant to work.</p>`;
    } else how = "";
    return `<div class="med"><p class="med-name"><b>${esc(i.name)}</b> <span class="badge">${esc(i.type)}</span>${names}</p>
      ${how}${i.description ? `<p class="med-desc"><b>In this trial:</b> ${esc(i.description)}</p>` : ""}</div>`;
  }

  function critList(items, cls) {
    if (!items.length) return "";
    const many = items.length > 6;
    return `<ul class="crit ${cls}">${items.map((c, k) =>
      `<li class="lv${c.level}${k >= 6 ? " extra" : ""}">${esc(c.text)}</li>`).join("")}
      ${many ? `<li class="more-li"><button type="button" class="linkish" data-more>Show all ${items.length}</button></li>` : ""}</ul>`;
  }

  function joinHTML(t) {
    const e = t.eligibility;
    const open = t.status === "RECRUITING" ? `<p class="t-open ok">This trial is <b>recruiting now</b>.</p>`
      : t.status === "NOT_YET_RECRUITING" ? `<p class="t-open">This trial <b>hasn't started recruiting yet</b>.</p>`
      : t.status === "ENROLLING_BY_INVITATION" ? `<p class="t-open">This trial <b>only enrolls people it invites</b>.</p>`
      : `<p class="t-open">This trial <b>isn't recruiting</b> (${esc(t.status_label.toLowerCase())}).</p>`;
    const contacts = t.contacts.length ? `<h4>Who to contact</h4><ul class="contacts">${t.contacts.map((c) => `<li>
        ${c.name ? `<b>${esc(c.name)}</b>` : ""}
        ${c.phone ? `<a href="tel:${esc(c.phone.replace(/[^\d+]/g, ""))}">${esc(c.phone)}</a>` : ""}
        ${c.email ? `<a href="mailto:${esc(c.email)}">${esc(c.email)}</a>` : ""}</li>`).join("")}</ul>` : "";
    return `${open}
      <div class="chips"><span>${esc(e.ages)}</span><span>${esc(e.sex)}</span>
        <span>${e.healthy_volunteers ? "Healthy volunteers welcome" : "For people with the condition"}</span></div>
      ${e.population ? `<p>${esc(e.population)}</p>` : ""}
      ${e.inclusion.length ? `<h4>You may be able to join if</h4>${critList(e.inclusion, "inc")}` : ""}
      ${e.exclusion.length ? `<h4>You usually can't join if</h4>${critList(e.exclusion, "exc")}` : ""}
      ${e.other.length && !e.inclusion.length ? `<h4>Requirements</h4>${critList(e.other, "inc")}` : ""}
      ${contacts}
      <p class="note">These lists are written for doctors. Only the study team can say whether someone qualifies;
        a person's own doctor can help read them.</p>`;
  }

  function whereHTML(t, near) {
    if (!t.places.length) return `<p class="empty">No sites listed yet.</p>`;
    const places = near ? [...t.places].sort((a, b) => (b.name === near) - (a.name === near)) : t.places;
    const us = t.places.filter((p) => p.group === "US").length;
    const summary = `<p>${num(t.site_count)} site${t.site_count === 1 ? "" : "s"}${t.open_site_count && t.open_site_count !== t.site_count ? `, ${num(t.open_site_count)} still open to new patients` : ""},
      ${us ? `in ${us} US state${us === 1 ? "" : "s"}` : "none in the US"}${t.places.length - us ? ` and ${t.places.length - us} other countr${t.places.length - us === 1 ? "y" : "ies"}` : ""}.
      ${near ? (t.us_states.includes(near) ? `<b>Open sites in ${esc(near)}</b> are listed first.` : `No open site in ${esc(near)}.`) : ""}</p>`;
    return summary + places.map((p) => `<details class="place" ${near && p.name === near ? "open" : ""}>
      <summary><span>${esc(p.name)}</span><span class="meta">${p.count} site${p.count === 1 ? "" : "s"}${p.open !== p.count ? `, ${p.open} open` : ""}</span></summary>
      <ul>${p.sites.map((s) => `<li class="${s.open ? "" : "closed"}"><b>${esc(s.facility)}</b>
        <div class="meta">${esc([s.city, s.zip].filter(Boolean).join(" "))}${s.status ? `. ${esc(s.status)}` : ""}</div>
        ${s.contact ? `<div class="meta">${s.contact.name ? esc(s.contact.name) : ""}
          ${s.contact.phone ? ` <a href="tel:${esc(s.contact.phone.replace(/[^\d+]/g, ""))}">${esc(s.contact.phone)}</a>` : ""}
          ${s.contact.email ? ` <a href="mailto:${esc(s.contact.email)}">${esc(s.contact.email)}</a>` : ""}</div>` : ""}</li>`).join("")}
        ${p.count > p.sites.length ? `<li class="meta">…and ${p.count - p.sites.length} more on ClinicalTrials.gov.</li>` : ""}</ul>
    </details>`).join("");
  }

  function outHTML(o) {
    return `<li><b>${esc(o.measure)}</b>${o.time_frame ? `<div class="meta">When: ${esc(o.time_frame)}</div>` : ""}</li>`;
  }

  function resultTable(o) {
    if (!o.rows.length) return "";
    const multi = o.rows.length > 1;
    return `<div class="scroll"><table class="rtable"><thead><tr>${multi ? "<th></th>" : ""}${o.groups.map((g) =>
      `<th scope="col">${esc(g.title)}${g.n != null ? `<span class="meta">${num(g.n)} people</span>` : ""}</th>`).join("")}</tr></thead>
      <tbody>${o.rows.map((r) => `<tr>${multi ? `<th scope="row">${esc(r.label)}</th>` : ""}${o.groups.map((g) => {
        const c = r.cells[g.id];
        const range = c && c.low != null && c.high != null ? `<span class="meta">${esc(String(c.low))} to ${esc(String(c.high))}</span>`
          : (c && c.spread != null ? `<span class="meta">± ${esc(String(c.spread))}</span>` : "");
        return `<td>${c ? esc(c.display) : "–"}${range}</td>`;
      }).join("")}</tr>`).join("")}</tbody></table></div>
      ${o.dispersion ? `<p class="meta">Small numbers under each value: ${esc(o.dispersion.toLowerCase())}.</p>` : ""}`;
  }

  function resultsHTML(t) {
    const r = t.results;
    const pubs = t.references.filter((x) => x.url).slice(0, 5);
    const pubHTML = pubs.length ? `<h4>Published papers</h4><ul class="pubs">${pubs.map((p) => `<li>${p.is_result ? '<span class="badge res">Results paper</span> ' : ""}
        <a href="${esc(p.url)}" target="_blank" rel="noopener">${esc(p.citation)}</a></li>`).join("")}</ul>` : "";
    if (!r) {
      const pc = t.dates.primary_completion;
      const when = pc && pc.date ? (pc.estimated ? `Main results are expected around ${monthYear(pc.date)}.`
        : `Main data collection finished in ${monthYear(pc.date)}. US law usually gives sponsors about a year to post results.`) : "";
      return `<p>No results have been posted to ClinicalTrials.gov yet. ${esc(when)}</p>${pubHTML}`;
    }
    const outcomes = r.outcomes.map((o) => `<article class="outcome">
        <p class="o-type"><span class="badge">${esc(o.type)} outcome</span></p>
        <h4>${esc(o.title)}</h4>
        ${o.time_frame ? `<p class="meta">Measured: ${esc(o.time_frame)}</p>` : ""}
        ${o.explained && o.plain.length ? `<ul class="plain">${o.plain.slice(1).map((s) => `<li>${esc(s)}</li>`).join("")}</ul>` : ""}
        ${resultTable(o)}
        ${o.analyses.length && !o.explained ? `<p class="meta">${o.analyses.map((a) => [a.estimate && a.value ? `${a.estimate}: ${a.value}` : "", a.p || ""].filter(Boolean).join(", ")).join("; ")}</p>` : ""}
      </article>`).join("");
    const se = r.side_effects;
    const seHTML = se ? `<h4>Side effects</h4><ul class="plain">${se.plain.map((s) => `<li>${esc(s)}</li>`).join("")}</ul>
      <div class="scroll"><table class="rtable"><thead><tr><th></th>${se.groups.map((g) => `<th scope="col">${esc(g.title)}</th>`).join("")}</tr></thead><tbody>
        <tr><th scope="row">Serious problems</th>${se.groups.map((g) => `<td>${g.serious.of ? `${num(g.serious.n)} of ${num(g.serious.of)} <span class="meta">${pctText(g.serious.pct)}</span>` : "–"}</td>`).join("")}</tr>
        <tr><th scope="row">Other side effects</th>${se.groups.map((g) => `<td>${g.other.of ? `${num(g.other.n)} of ${num(g.other.of)} <span class="meta">${pctText(g.other.pct)}</span>` : "–"}</td>`).join("")}</tr>
        ${se.groups.some((g) => g.deaths.of) ? `<tr><th scope="row">Deaths, any cause</th>${se.groups.map((g) => `<td>${g.deaths.of ? `${num(g.deaths.n)} of ${num(g.deaths.of)} <span class="meta">${pctText(g.deaths.pct)}</span>` : "–"}</td>`).join("")}</tr>` : ""}
      </tbody></table></div>
      ${se.time_frame ? `<p class="meta">Recorded over: ${esc(se.time_frame)}${se.groups.some((g) => g.deaths.of) ? " Deaths include any cause during that time, such as the disease itself." : ""}</p>` : ""}` : "";
    return `<p class="caveat">${esc(r.caveat)}</p>
      ${r.posted ? `<p class="meta">Results first posted ${esc(shortDate(r.posted))}. Showing ${r.outcomes.length} of ${r.outcome_total} measures, main ones first.</p>` : ""}
      ${outcomes}${seHTML}
      ${r.limitations ? `<details><summary>Limits the sponsor noted</summary><p>${esc(r.limitations)}</p></details>` : ""}
      ${pubHTML}`;
  }

  return { openList, openTrial };
})();
