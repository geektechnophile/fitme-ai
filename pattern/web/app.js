/* fitme studio — vanilla JS, no build step. Talks only to relative /api paths. */

const $ = (sel, root = document) => root.querySelector(sel);
const $$ = (sel, root = document) => [...root.querySelectorAll(sel)];

const state = {
  catalog: [],
  avatars: [],
  jobs: [],
  gender: "female",
  size: "m",
  selected: null,
  job: null,
  tab: "pattern",
  live: [],
  ui_console: [],
  busy: false,
  sweep: null,
  vlm: null,
  spec: null,
  extract: null,
  photo: null,
};

const fmt = (n, d = 2) =>
  n === null || n === undefined || Number.isNaN(n) ? "—" : Number(n).toFixed(d);
const esc = (s) =>
  String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[c]);
const avatarId = () => `${state.gender}-${state.size}`;

/* ------------------------------------------------------------------ utils */

async function api(path, opts = {}) {
  const res = await fetch(path, opts);
  const text = await res.text();
  let data;
  try { data = text ? JSON.parse(text) : {}; } catch { data = { detail: text }; }
  if (!res.ok) throw new Error(data.detail || `${res.status} ${res.statusText}`);
  return data;
}

let toastTimer;
function toast(msg, bad = false) {
  const el = $("#toast");
  el.textContent = msg;
  el.className = "toast show" + (bad ? " bad" : "");
  clearTimeout(toastTimer);
  toastTimer = setTimeout(() => (el.className = "toast"), bad ? 6000 : 2800);
}

async function copyText(text, label = "copied") {
  try {
    await navigator.clipboard.writeText(text);
    toast(`${label} (${text.length.toLocaleString()} chars)`);
    return;
  } catch { /* clipboard blocked on plain http — fall back */ }
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.style.position = "fixed";
  ta.style.opacity = "0";
  document.body.appendChild(ta);
  ta.select();
  try { document.execCommand("copy"); toast(`${label} (${text.length.toLocaleString()} chars)`); }
  catch { toast("clipboard blocked — select the text from the Operations tab", true); }
  ta.remove();
}

/* ------------------------------------------------------------------- boot */

async function boot() {
  try {
    const [health, catalog, avatars, jobs] = await Promise.all([
      api("/api/health"),
      api("/api/catalog"),
      api("/api/avatars"),
      api("/api/jobs"),
    ]);
    state.catalog = catalog.items;
    state.avatars = avatars.avatars;
    state.jobs = jobs;
    renderStats(health);
    renderSizes();
    renderCatalog();
    renderJobsIfVisible();
    loadVlm();
  } catch (err) {
    toast(`cannot reach the API: ${err.message}`, true);
  }
}

function renderStats(health) {
  const jobs = state.jobs;
  const passed = jobs.filter((j) => j.passed).length;
  $("#stats").innerHTML = `
    <span class="chip">garments <b>${health.garments}</b></span>
    <span class="chip">avatars <b>${health.avatars}</b></span>
    <span class="chip">jobs <b>${jobs.length}</b></span>
    <span class="chip ${jobs.length && passed === jobs.length ? "ok" : ""}">
      qa <b>${passed}/${jobs.length || 0}</b></span>`;
}

/* ---------------------------------------------------------------- sidebar */

function renderSizes() {
  const rows = state.avatars.filter((a) => a.gender === state.gender);
  const order = ["S", "M", "L"];
  $("#sizes").innerHTML = order
    .map((size) => {
      const a = rows.find((r) => r.size === size);
      if (!a) return "";
      const active = state.size === size.toLowerCase() ? " active" : "";
      return `<button class="size${active}" data-size="${size.toLowerCase()}">
        <b>${size}</b>
        <span>${Math.round(a.bust_chest / 10)}/${Math.round(a.waist / 10)}/${Math.round(a.hip / 10)}</span>
        <span>${Math.round(a.height / 10)} cm</span>
      </button>`;
    })
    .join("");
  $$("#sizes .size").forEach((b) =>
    b.addEventListener("click", () => {
      state.size = b.dataset.size;
      renderSizes();
      if (state.selected) draftHint();
    })
  );
}

function renderCatalog() {
  const q = $("#search").value.trim().toLowerCase();
  const items = state.catalog.filter((i) => {
    if (i.gender !== state.gender) return false;
    if (!q) return true;
    return `${i.name} ${i.category} ${i.id}`.toLowerCase().includes(q);
  });
  $("#cat-count").textContent = `${items.length}`;
  $("#catalog").innerHTML = items
    .map(
      (i) => `<div class="item${state.selected?.id === i.id ? " active" : ""}" data-id="${i.id}">
        <img class="thumb" src="/thumbs/${i.id}.png" alt="" loading="lazy"
             onerror="this.classList.add('missing')">
        <div class="meta">
          <div class="name">${esc(i.name)}</div>
          <div class="id">${i.id} · ${i.silhouette} · ease ${fmt(i.ease_cm, 1)} cm</div>
        </div>
        <div class="cat">${esc(i.category)}</div>
      </div>`
    )
    .join("");
  $$("#catalog .item").forEach((el) =>
    el.addEventListener("click", () => selectItem(el.dataset.id))
  );
}

/* --------------------------------------------------------------- selection */

function selectItem(id) {
  const item = state.catalog.find((i) => i.id === id);
  if (!item) return;
  state.selected = item;
  state.job = null;
  state.live = [];
  state.gender = item.gender;
  state.size = (item.avatar.split("-")[1] || "m").toLowerCase();
  $$("#gender button").forEach((b) => b.classList.toggle("active", b.dataset.gender === state.gender));
  renderSizes();
  renderCatalog();
  renderHead();
  renderPane();
}

function renderHead() {
  const i = state.selected;
  const el = $("#selected");
  if (!i) return;
  el.innerHTML = `
    <div>
      <h1>${esc(i.name)}</h1>
      <div class="sub">${i.id} · ${esc(i.category)} · drafted for <b>${avatarId()}</b></div>
      <div class="tags">
        <span class="tag">${i.silhouette}</span>
        <span class="tag">neck ${i.neckline}</span>
        <span class="tag">sleeve ${i.sleeve}</span>
        <span class="tag">length ${i.length}</span>
        <span class="tag">ease ${fmt(i.ease_cm, 1)} cm</span>
        <span class="tag">${i.fabric_gsm} gsm</span>
        <span class="tag">stretch ${fmt(i.stretch_pct, 0)}%</span>
      </div>
    </div>
    <div class="head-actions">
      ${stageStrip(state.job?.stages)}
      <button class="btn primary" id="draft-btn">Draft pattern</button>
    </div>`;
  $("#draft-btn").addEventListener("click", () => draft(false));
}

const STAGE_LABELS = { selector: "1 · select", drafter: "2 · draft", cad: "3 · cad" };

function stageStrip(stages) {
  if (!stages?.length) return "";
  return `<div class="stage-strip">${stages
    .map(
      (s) =>
        `<span class="stage" title="${esc(s.name)} — ${esc(s.detail || "")}">
           <b>${esc(STAGE_LABELS[s.key] || s.key)}</b>
           <em>${fmt(s.duration_ms, 0)} ms</em></span>`
    )
    .join('<span class="arrow">›</span>')}</div>`;
}

function draftHint() {
  // keep the header honest when the avatar changes under a loaded job
  if (state.selected) renderHead();
  if (state.job) renderPane();
}

/* ------------------------------------------------------------------ draft */

async function draft() {
  if (!state.selected || state.busy) return;
  state.busy = true;
  state.live = [];
  state.tab = "operations";
  $$("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === "operations"));
  renderPane();
  const btn = $("#draft-btn");
  if (btn) { btn.disabled = true; btn.textContent = "Drafting…"; }

  const started = performance.now();
  try {
    const done = await streamJob("/api/draft/stream", {
      item_id: state.selected.id, avatar: avatarId(), pdf: true,
    });
    adoptJob(done);
    const wall = Math.round(performance.now() - started);
    toast(`${done.garment} drafted in ${wall} ms · ${done.counts.seams_pass}/${done.counts.seams_total} seams pass`);
  } catch (err) {
    toast(`draft failed: ${err.message}`, true);
    state.live.push({ name: "draft failed", status: "ERROR", detail: err.message, duration_ms: 0 });
    renderPane();
  } finally {
    state.busy = false;
    const b = $("#draft-btn");
    if (b) { b.disabled = false; b.textContent = "Draft pattern"; }
  }
}

/* --------------------------------------------------------------- ai brief */

async function loadVlm() {
  const badge = $("#vlm-badge");
  if (!badge) return;
  try {
    const info = await api("/api/vlm");
    state.vlm = info;
    const live = info.reachable && info.backend !== "heuristic";
    badge.textContent = live ? `${info.backend} · ${info.model}` : "offline parser";
    badge.className = `vlm-badge ${live ? "ok" : "off"}`;
    badge.title = live
      ? `${info.model} at ${info.url} (${info.licence})`
      : "no model reachable — the deterministic brief parser answers instead";
  } catch {
    badge.textContent = "no API";
    badge.className = "vlm-badge off";
  }
}

function readPhoto() {
  const input = $("#photo");
  const file = input?.files?.[0];
  if (!file) return Promise.resolve(null);
  if (file.size > 6 * 1024 * 1024) {
    toast("photo is too large (6 MB limit)", true);
    return Promise.resolve(null);
  }
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(String(reader.result).split(",")[1] || null);
    reader.onerror = () => reject(new Error("could not read the photo"));
    reader.readAsDataURL(file);
  });
}

async function extractBrief() {
  const brief = $("#brief").value.trim();
  if (brief.length < 3) return toast("type a brief first", true);
  const btn = $("#extract-btn");
  btn.disabled = true;
  btn.textContent = "Reading…";
  const box = $("#extract-out");
  try {
    const image_b64 = await readPhoto();
    const out = await api("/api/extract", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ brief, image_b64, avatar: avatarId() }),
    });
    state.extract = out;
    state.spec = out.spec;
    renderExtract();
    toast(`${out.spec.name} · ${out.source} in ${Math.round(out.latency_ms)} ms`);
  } catch (err) {
    box.innerHTML = `<p class="provenance"><span class="tag warn">failed</span>${esc(err.message)}</p>`;
    toast(`extract failed: ${err.message}`, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "Read brief";
  }
}

function renderExtract() {
  const out = state.extract;
  const box = $("#extract-out");
  if (!out) return;
  const s = out.spec;
  const tags = [
    `<span class="tag">${esc(out.source)}</span>`,
    `<span class="tag">${esc(out.model)}</span>`,
    `<span class="tag ${out.attempts > 1 ? "warn" : "good"}">${out.attempts} attempt${out.attempts > 1 ? "s" : ""}${out.repaired ? " · repaired" : ""}</span>`,
    `<span class="tag">${Math.round(out.latency_ms)} ms</span>`,
  ];
  if (out.warnings?.length) tags.push(`<span class="tag warn">${esc(out.warnings[0])}</span>`);
  const prev = out.panels_preview || {};
  box.innerHTML = `
    <div class="provenance">${tags.join("")}</div>
    <dl class="field-grid">
      <dt>garment</dt><dd>${esc(s.name)} · <span class="muted">${esc(s.id)}</span></dd>
      <dt>block</dt><dd>${esc(s.design.silhouette)} · ${esc(s.category)} · <span class="muted">${esc(s.avatar)}</span></dd>
      <dt>neck / sleeve</dt><dd>${esc(s.neckline)} / ${esc(s.sleeve)}</dd>
      <dt>length</dt><dd>${esc(s.length)} · flare ${fmt(s.design.flare_mm, 0)} mm</dd>
      <dt>fabric</dt><dd>${s.fabric_gsm} gsm · ${fmt(s.stretch_pct, 0)}% stretch · ${fmt(s.ease_cm, 1)} cm ease</dd>
      <dt>allowance</dt><dd>${fmt(s.seam_allowance_cm, 1)} cm</dd>
      <dt>dry run</dt><dd>${prev.ok ? `${prev.seams_pass}/${prev.seams_total} seams · ${prev.panels.length} panels` : "—"}</dd>
    </dl>
    <div class="actions">
      <button class="btn" id="draft-spec">Draft this pattern</button>
      <button class="btn ghost" id="copy-spec">spec.json</button>
    </div>`;
  $("#draft-spec").addEventListener("click", draftSpec);
  $("#copy-spec").addEventListener("click", () =>
    copyText(JSON.stringify(state.spec, null, 2), "spec.json copied")
  );
}

async function draftSpec() {
  if (!state.spec || state.busy) return;
  state.busy = true;
  state.live = [];
  state.tab = "operations";
  $$("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === "operations"));
  renderPane();
  const btn = $("#draft-spec");
  if (btn) { btn.disabled = true; btn.textContent = "Drafting…"; }
  try {
    const src = state.extract || {};
    const provenance = {
      source: src.source || "catalog",
      backend: src.backend || "",
      model: src.model || "",
      attempts: src.attempts || 1,
      repaired: Boolean(src.repaired),
      latency_ms: src.latency_ms || 0,
      notes: src.notes || [],
      errors: src.errors || [],
      warnings: src.warnings || [],
    };
    const done = await streamJob("/api/draft/spec", { spec: state.spec, pdf: true, provenance });
    adoptJob(done);
    toast(`${done.garment} drafted · ${done.counts.seams_pass}/${done.counts.seams_total} seams pass`);
  } catch (err) {
    toast(`draft failed: ${err.message}`, true);
    state.live.push({ name: "draft failed", status: "ERROR", detail: err.message, duration_ms: 0 });
    renderPane();
  } finally {
    state.busy = false;
    const b = $("#draft-spec");
    if (b) { b.disabled = false; b.textContent = "Draft this pattern"; }
  }
}

/* ---------------------------------------------------------------- streaming */

async function streamJob(url, body) {
  const res = await fetch(url, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!res.ok || !res.body) throw new Error(`stream failed: ${res.status}`);
  const reader = res.body.getReader();
  const decoder = new TextDecoder();
  let buf = "";
  let done = null;
  while (true) {
    const { value, done: finished } = await reader.read();
    if (finished) break;
    buf += decoder.decode(value, { stream: true });
    let idx;
    while ((idx = buf.indexOf("\n")) >= 0) {
      const line = buf.slice(0, idx).trim();
      buf = buf.slice(idx + 1);
      if (!line) continue;
      let evt;
      try { evt = JSON.parse(line); } catch { continue; }
      if (evt.type === "op") {
        state.live.push(evt);
        if (state.tab === "operations") renderPane();
      } else if (evt.type === "error") {
        throw new Error(evt.detail);
      } else if (evt.type === "done") {
        done = evt.job;
      }
    }
  }
  if (!done) throw new Error("stream ended without a result");
  return done;
}

function adoptJob(done) {
  state.job = done;
  state.live = done.ops?.ops || state.live;
  state.tab = "pattern";
  $$("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === "pattern"));
  state.jobs.unshift({
    job_id: done.job_id, spec_id: done.spec_id, garment: done.garment, avatar: done.avatar,
    created_at: done.created_at, passed: done.passed, counts: done.counts,
    total_ms: done.total_ms, has_pdf: true,
  });
  renderStats({ garments: state.catalog.length, avatars: state.avatars.length });
  if (state.selected) renderHead();
  renderPane();
}

/* ------------------------------------------------------------------- tabs */

function renderPane() {
  const pane = $("#pane");
  const job = state.job;
  if (state.tab === "operations") return renderOperations(pane);
  if (state.tab === "logs") return renderLogs(pane);
  if (!job) {
    pane.innerHTML = `<div class="empty"><p class="muted">Draft a garment to see ${
      state.tab === "pattern" ? "its pattern" : state.tab === "seams" ? "seam QA" : "measurements"
    } here.</p></div>`;
    return;
  }
  if (state.tab === "pattern") renderPattern(pane, job);
  if (state.tab === "measurements") renderMeasurements(pane, job);
  if (state.tab === "seams") renderSeams(pane, job);
}

function renderPattern(pane, job) {
  const file = (name, label) =>
    `<a href="/files/${job.job_id}/${name}" target="_blank" rel="noopener">${label}</a>`;
  pane.innerHTML = `
    <div class="card">
      <div class="pattern-wrap">
        <img src="/files/${job.job_id}/panels_raw.svg" alt="pattern sheet for ${esc(job.garment)}">
      </div>
      <div class="legend">
        <span><i style="border-color:#c02020"></i>cut line</span>
        <span><i style="border-color:#1f5fbf"></i>stitch line</span>
        <span><i style="border-color:#1a7f37"></i>grainline</span>
        <span><i style="border-color:#000"></i>notches</span>
      </div>
      <div class="downloads">
        ${file("pattern_aama.dxf", "AAMA DXF (R12, mm)")}
        ${file("pattern_1to1.pdf", "1:1 PDF (A4 tiles)")}
        ${file("panels_raw.svg", "SVG")}
        ${file("preview.png", "PNG")}
        ${file("measurements_chart.csv", "chart CSV")}
        ${file("spec.json", "spec.json")}
        ${file("stitch_pairs.json", "stitch_pairs.json")}
        ${file("qa_report.json", "qa_report.json")}
        ${file("cut_report.json", "cut_report.json")}
        ${file("panels.json", "panels.json")}
        ${file("spec.provenance.json", "spec.provenance.json")}
      </div>
      <div class="section-title">job</div>
      <table>
        <tbody>
          <tr><td>job id</td><td class="num">${job.job_id}</td></tr>
          <tr><td>avatar</td><td class="num">${job.avatar}</td></tr>
          <tr><td>panels</td><td class="num">${job.qa.panels.length}</td></tr>
          <tr><td>seams</td><td class="num">${job.counts.seams_pass} pass / ${job.counts.seams_warn} warn / ${job.counts.seams_fail} fail</td></tr>
          <tr><td>operations</td><td class="num">${job.ops.ops.length} in ${fmt(job.total_ms, 0)} ms</td></tr>
          <tr><td>cut shapes</td><td class="num">${job.cut ? `${job.cut.panels.filter((c) => c.verdict !== "FAIL").length}/${job.cut.panels.length} valid` : "—"}</td></tr>
          <tr><td>verdict</td><td class="num"><span class="badge ${job.passed ? "PASS" : "FAIL"}">${job.passed ? "PASS" : "FAIL"}</span></td></tr>
        </tbody>
      </table>
    </div>`;
}

function renderMeasurements(pane, job) {
  const body = job.chart.body_mm;
  const fin = job.chart.finished_mm;
  const ease = job.chart.ease_mm;
  const bodyRows = Object.entries(body)
    .filter(([, v]) => typeof v === "number")
    .map(([k, v]) => `<tr><td>${esc(k.replace(/_/g, " "))}</td><td class="num">${fmt(v, 1)}</td></tr>`)
    .join("");
  const finRows = Object.entries(fin)
    .map(([k, v]) => `<tr><td>${esc(k.replace(/_/g, " "))}</td><td class="num">${fmt(v, 1)}</td></tr>`)
    .join("");
  const panelRows = job.chart.panels
    .map((p) => {
      const edges = Object.entries(p.edges)
        .map(([tag, len]) => `${tag} ${fmt(len, 1)}`)
        .join(" · ");
      return `<tr>
        <td>${esc(p.label)}</td>
        <td>${esc(p.cut)}</td>
        <td class="num">${fmt(p.area_mm2, 0)}</td>
        <td class="num">${fmt(p.cut_area_mm2, 0)}</td>
        <td class="muted" style="font-size:12px">${esc(edges)}</td>
      </tr>`;
    })
    .join("");

  pane.innerHTML = `
    <div class="card">
      <div class="banner">Body in millimetres · ease applied ${fmt(ease.bust, 1)} mm at the bust,
        ${fmt(ease.waist, 1)} mm at the waist, ${fmt(ease.cap, 1)} mm in the sleeve cap.</div>
      <div class="section-title">body</div>
      <div class="table-wrap"><table><tbody>${bodyRows}</tbody></table></div>
      <div class="section-title">finished garment</div>
      <div class="table-wrap"><table><tbody>${finRows}</tbody></table></div>
      <div class="section-title">panels</div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>panel</th><th>cut</th><th class="num">stitch mm²</th><th class="num">cut mm²</th><th>edge lengths (mm)</th></tr></thead>
          <tbody>${panelRows}</tbody>
        </table>
      </div>
    </div>`;
}

function renderSeams(pane, job) {
  const rows = job.pairs.pairs
    .map(
      (p) => `<tr>
        <td>${esc(p.label)}</td>
        <td class="num">${fmt(sumRefs(p.a), 2)}</td>
        <td class="num">${fmt(sumRefs(p.b), 2)}</td>
        <td class="num">${fmt(p.ease_mm, 2)}</td>
        <td class="num">${fmt(p.net_mm, 6)}</td>
        <td><span class="badge ${p.verdict}">${p.verdict}</span></td>
      </tr>`
    )
    .join("");
  const pan = job.qa.panels
    .map(
      (p) => `<tr>
        <td>${esc(p.name)}</td>
        <td><span class="badge ${p.verdict}">${p.verdict}</span></td>
        <td class="num">${fmt(p.sa_min_mm, 1)}–${fmt(p.sa_max_mm, 1)}</td>
        <td class="num">${fmt(p.sa_error_max_mm, 6)}</td>
        <td class="num">${p.cut_valid ? "valid" : "INVALID"}</td>
        <td class="num">${p.holes}</td>
        <td class="num">${p.contains_stitch ? "yes" : "NO"}</td>
      </tr>`
    )
    .join("");
  pane.innerHTML = `
    <div class="card">
      <div class="banner">Net is <code>(b − a − ease)</code>. Every seam is matched by construction;
        tolerance is ${fmt(job.qa.tolerance_mm, 1)} mm.</div>
      <div class="section-title">seam pairs</div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>seam</th><th class="num">a mm</th><th class="num">b mm</th><th class="num">ease</th><th class="num">net mm</th><th>verdict</th></tr></thead>
          <tbody>${rows}</tbody>
        </table>
      </div>
      <div class="section-title">cut shapes</div>
      <div class="table-wrap">
        <table>
          <thead><tr><th>panel</th><th>verdict</th><th class="num">allowance</th><th class="num">sa error</th><th class="num">polygon</th><th class="num">holes</th><th class="num">contains stitch</th></tr></thead>
          <tbody>${pan}</tbody>
        </table>
      </div>
    </div>`;
}

const sumRefs = (refs) => refs.reduce((t, r) => t + r.length_mm * (r.count || 1), 0);

/* ------------------------------------------------------------- operations */

function renderOperations(pane) {
  const job = state.job;
  const ops = state.busy ? state.live : job ? job.ops.ops : state.live;
  const total = ops.reduce((t, o) => t + (o.duration_ms || 0), 0);
  const timeline = ops
    .map(
      (o, idx) => `<div class="op ${o.status || "OK"} ${state.busy && idx === ops.length - 1 ? "running" : ""}">
        <span class="dot"></span>
        <span class="stage-tag" title="component ${esc(o.stage || "")}">${esc((o.stage || "").slice(0, 3))}</span>
        <span class="nm">${esc(o.name)}</span>
        <span class="dt" title="${esc(o.detail || "")}">${esc(o.detail || "")}</span>
        <span class="ms ${o.duration_ms ? "" : "zero"}">${o.duration_ms ? fmt(o.duration_ms, 0) + " ms" : "—"}</span>
      </div>`
    )
    .join("");

  const jobRows = state.jobs
    .map(
      (j) => `<tr data-job="${j.job_id}" class="jobrow" style="cursor:pointer">
        <td>${esc(j.job_id)}</td>
        <td>${esc(j.garment || "")}</td>
        <td>${esc(j.avatar || "")}</td>
        <td class="num">${j.counts?.seams_pass ?? "—"}/${j.counts?.seams_total ?? "—"}</td>
        <td class="num">${fmt(j.total_ms, 0)} ms</td>
        <td><span class="badge ${j.passed ? "PASS" : "FAIL"}">${j.passed ? "PASS" : "FAIL"}</span></td>
      </tr>`
    )
    .join("");

  const sweepBanner = state.sweep
    ? `<div class="banner ${state.sweep.failed ? "bad" : ""}">
         QA sweep: <b>${state.sweep.passed}/${state.sweep.total}</b> garments pass ·
         worst seam ${fmt(state.sweep.worst_net_mm, 6)} mm ·
         ${state.sweep.elapsed_ms} ms
       </div>`
    : "";

  pane.innerHTML = `
    <div class="card">
      ${sweepBanner}
      <div class="section-title">${state.busy ? "running…" : job ? `operations · ${esc(job.job_id)}` : "operations"}</div>
      ${
        ops.length
          ? `<div class="timeline">${timeline}</div>
             <div class="timeline-foot">
               <span>${ops.length} operations · ${fmt(total, 0)} ms total</span>
               <span>
                 <button class="btn ghost" id="copy-timeline">Copy timeline JSON</button>
                 ${job ? `<a class="btn ghost" href="/files/${job.job_id}/ops.json" target="_blank">ops.json</a>` : ""}
               </span>
             </div>`
          : `<div class="empty"><p class="muted">${state.busy ? "waiting for the first operation…" : "No run yet. Draft a garment."}</p></div>`
      }
    </div>
    <div class="card">
      <div class="section-title">all runs on disk</div>
      ${
        jobRows
          ? `<div class="table-wrap"><table>
               <thead><tr><th>job</th><th>garment</th><th>avatar</th><th class="num">seams</th><th class="num">time</th><th>verdict</th></tr></thead>
               <tbody>${jobRows}</tbody></table></div>`
          : `<div class="empty"><p class="muted">No jobs yet.</p></div>`
      }
    </div>`;

  $("#copy-timeline")?.addEventListener("click", () =>
    copyText(JSON.stringify({ job: job?.job_id, ops }, null, 2), "timeline copied")
  );
  $$(".jobrow").forEach((row) =>
    row.addEventListener("click", async () => {
      try {
        const data = await api(`/api/jobs/${row.dataset.job}`);
        state.job = data;
        state.live = data.ops.ops;
        state.selected = state.catalog.find((i) => i.id === data.spec_id) || state.selected;
        renderHead();
        state.tab = "pattern";
        $$("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === "pattern"));
        renderPane();
      } catch (err) {
        toast(err.message, true);
      }
    })
  );
}

/* ------------------------------------------------------------------- logs */

const LEVEL_ORDER = { ERROR: 0, CRITICAL: 0, WARNING: 1, WARN: 1, INFO: 2, DEBUG: 3 };

function logRows(lines) {
  if (!lines.length) return `<div class="empty"><p class="muted">Nothing logged yet.</p></div>`;
  return `<div class="logbox">${lines
    .map(
      (l) => `<div class="logline ${esc(l.level)}">
        <span class="lt">${new Date((l.t || 0) * 1000).toLocaleTimeString()}</span>
        <span class="lv">${esc(l.level)}</span>
        <span class="lp">${esc(l.process)}</span>
        <span class="lm">${esc(l.message)}</span>
      </div>`
    )
    .join("")}</div>`;
}

async function renderLogs(pane) {
  pane.innerHTML = `<div class="empty"><p class="muted">reading logs…</p></div>`;
  let apiLog = { lines: [], count: 0 };
  let jobLog = { lines: [], count: 0 };
  try {
    [apiLog, jobLog] = await Promise.all([
      api("/api/logs/api?limit=300"),
      api("/api/logs/jobs?limit=400"),
    ]);
  } catch (err) {
    pane.innerHTML = `<div class="empty"><p class="muted">${esc(err.message)}</p></div>`;
    return;
  }
  if (state.tab !== "logs") return; // user moved on while we were fetching
  const apiLines = [...apiLog.lines].sort((x, y) => (LEVEL_ORDER[x.level] ?? 9) - (LEVEL_ORDER[y.level] ?? 9));
  const sources = [
    ...new Set(jobLog.lines.map((l) => l.process)),
  ];
  pane.innerHTML = `
    <div class="card">
      <div class="section-title">server · ${apiLog.count} lines captured</div>
      ${logRows(apiLines.slice(-300))}
      <div class="timeline-foot">
        <span>${apiLines.length} lines shown · ring buffer keeps the last 4000</span>
        <span>
          <button class="btn ghost" id="copy-api-log">Copy server log</button>
          <a class="btn ghost" href="/api/logs/bundle" download>Download all logs (.zip)</a>
        </span>
      </div>
    </div>
    <div class="card">
      <div class="section-title">jobs · ${sources.length} source${sources.length === 1 ? "" : "s"}</div>
      ${logRows(jobLog.lines.slice(-400))}
      <div class="timeline-foot">
        <span>${jobLog.count} stage records across every job directory</span>
        <span><button class="btn ghost" id="copy-job-log">Copy job log</button></span>
      </div>
    </div>`;
  $("#copy-api-log").addEventListener("click", () =>
    copyText(apiLines.map((l) => `${l.level} ${l.process} ${l.message}`).join("\n"), "server log copied")
  );
  $("#copy-job-log").addEventListener("click", () =>
    copyText(jobLog.lines.map((l) => `${l.process} · ${l.message}`).join("\n"), "job log copied")
  );
}

function renderJobsIfVisible() {
  if (state.tab === "operations" || state.tab === "logs") renderPane();
}

/* ----------------------------------------------------------------- sweep */

async function sweep() {
  const btn = $("#sweep");
  btn.disabled = true;
  btn.textContent = "Sweeping…";
  try {
    state.sweep = await api("/api/sweep", { method: "POST" });
    toast(`QA sweep: ${state.sweep.passed}/${state.sweep.total} pass`);
  } catch (err) {
    toast(err.message, true);
  } finally {
    btn.disabled = false;
    btn.textContent = "QA sweep · all 100";
    if (state.tab !== "operations") {
      state.tab = "operations";
      $$("#tabs button").forEach((b) => b.classList.toggle("active", b.dataset.tab === "operations"));
    }
    renderPane();
  }
}

/* ------------------------------------------------------------------ wire */

function wire() {
  $$("#gender button").forEach((b) =>
    b.addEventListener("click", () => {
      state.gender = b.dataset.gender;
      $$("#gender button").forEach((x) => x.classList.toggle("active", x === b));
      renderSizes();
      renderCatalog();
      if (state.selected && state.selected.gender !== state.gender) {
        state.selected = null;
        state.job = null;
        $("#selected").innerHTML = `<div class="empty"><p class="big">No garment selected</p>
          <p class="muted">Pick one from the ${state.gender} catalog.</p></div>`;
        renderPane();
      }
    })
  );
  $("#search").addEventListener("input", renderCatalog);
  $("#extract-btn").addEventListener("click", extractBrief);
  $("#brief").addEventListener("keydown", (e) => {
    if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) extractBrief();
  });
  $("#photo").addEventListener("change", () => {
    const file = $("#photo").files?.[0];
    const label = $("#photo-name");
    label.textContent = file ? file.name.slice(0, 18) : "+ photo";
    label.parentElement.classList.toggle("set", Boolean(file));
  });
  $$("#tabs button").forEach((b) =>
    b.addEventListener("click", () => {
      state.tab = b.dataset.tab;
      $$("#tabs button").forEach((x) => x.classList.toggle("active", x === b));
      renderPane();
    })
  );
  $("#sweep").addEventListener("click", sweep);
  $("#copy-all").addEventListener("click", async () => {
    let server = { lines: [] };
    try {
      server = await api("/api/logs/api?limit=200");
    } catch {
      /* the server log is a bonus; the client capture must still be copyable */
    }
    copyText(
      JSON.stringify(
        {
          captured_at: new Date().toISOString(),
          job: state.job?.job_id ?? null,
          ops: state.job?.ops?.ops ?? state.live,
          jobs: state.jobs,
          sweep: state.sweep,
          server_log: server.lines,
          ui_console: state.ui_console,
        },
        null,
        2
      ),
      "log bundle copied"
    );
  });
  const capture = (name, detail) => {
    const line = { t: Date.now() / 1000, level: "ERROR", process: "ui", message: `${name} · ${detail}` };
    state.live.push({ name, status: "ERROR", detail, duration_ms: 0 });
    state.ui_console.push(line);
    if (state.ui_console.length > 200) state.ui_console.shift();
    if (state.tab === "logs") renderPane();
  };
  window.addEventListener("error", (e) => capture("ui error", e.message));
  window.addEventListener("unhandledrejection", (e) => capture("ui rejection", String(e.reason)));
  const nativeWarn = console.warn.bind(console);
  console.warn = (...args) => {
    state.ui_console.push({
      t: Date.now() / 1000, level: "WARNING", process: "ui", message: args.map(String).join(" "),
    });
    if (state.ui_console.length > 200) state.ui_console.shift();
    nativeWarn(...args);
  };
}

wire();
boot();
