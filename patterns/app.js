/* fitme-ai · pattern sheet viewer ---------------------------------------
   Loads patterns/manifest.json, inlines each SVG (so line conventions can be
   toggled with CSS), and offers zoom / pan / print / create / delete. */

const $ = (sel) => document.querySelector(sel);

const LAYERS = [
  { id: "cut",    label: "Cut",    color: "#101418" },
  { id: "sa",     label: "S/A",    color: "#8a929d" },
  { id: "grain",  label: "Grain",  color: "#1f4ed8" },
  { id: "fold",   label: "Fold",   color: "#101418" },
  { id: "notch",  label: "Notch",  color: "#d81f2a" },
  { id: "stitch", label: "Stitch", color: "#0b7a5a" },
  { id: "dim",    label: "Dims",   color: "#39404c" },
  { id: "grid",   label: "Grid",   color: "#e8ebf0" },
  { id: "text",   label: "Text",   color: "#6d7682" }
];

/* target id -> what it builds; ids match scripts/build_all.py --target */
const TARGETS = {
  all:    "All sheets",
  shirt:  "Men's Oxford Shirt",
  jeans:  "Men's 5-Pocket Jeans",
  hoodie: "Men's Pullover Hoodie"
};

const state = {
  sheets: [], index: 0, scale: 1, x: 0, y: 0,
  w: 1900, h: 1350, api: false, loaded: false, busy: false, logText: ""
};

/* generation state — nothing runs until the user picks garment + size + fabric */
const GEN = {
  IDLE:  "IDLE — AWAITING GARMENT SELECTION",
  RUN:   "GENERATING & VALIDATING",
  RETRY: "RETRYING",
  PASS:  "PASSED (>=95%)",
  FAIL:  "FAILED VALIDATION",
  idle:  "IDLE — AWAITING GARMENT SELECTION",
  run:   "GENERATING & VALIDATING",
  retry: "RETRYING",
  pass:  "PASSED (>=95%)",
  fail:  "FAILED VALIDATION"
};

function setGenState(kind, detail) {
  const el = $("#genState");
  const text = GEN[kind] || kind;
  if (el) {
    el.dataset.state = kind.toLowerCase();
    el.textContent = text;
  }
  const sub = $("#genDetail");
  if (sub) sub.textContent = detail || "";
  state.genState = kind;
}

/* catalog picker state (filled from /api/catalog) */
const picker = { data: null, audience: "men", category: "outerwear",
                 garment: null, size: null, fabric: "", coll: "" };

/* ---------------------------------------------------------------- data -- */
async function loadManifest() {
  try {
    const res = await fetch("manifest.json?ts=" + Date.now(), { cache: "no-store" });
    if (!res.ok) throw new Error(res.status);
    const data = await res.json();
    state.sheets = Array.isArray(data.sheets) ? data.sheets : [];
    state.meta = data;
    paintHead();
    return true;
  } catch (e) {
    state.sheets = [];
    paintHead();
    return false;
  }
}

function paintHead(offline) {
  const sheets = state.sheets.length;
  const pieces = state.sheets.reduce((n, s) => n + (s.pieces ? s.pieces.length : 0), 0);
  $("#headSub").textContent = sheets
    ? `${sheets} SHEET${sheets === 1 ? "" : "S"} · ${pieces} PIECES · 1:1 VECTOR · SVG + DXF`
    : "NO SHEET IN MEMORY · NOTHING IS GENERATED UNTIL YOU ASK";
  if (offline) $("#headSub").textContent += " (STATIC)";
}

function renderRail() {
  const box = $("#sheetList");
  const delAll = $("#deleteAllBtn");
  if (delAll) {
    delAll.disabled = !state.sheets.length;
    delAll.textContent = state.sheets.length > 1
      ? `Delete all (${state.sheets.length})` : "Delete all";
  }
  box.innerHTML = "";
  if (!state.sheets.length) {
    box.innerHTML =
      `<div class="rail-empty">no sheets<br><span>build one with <b>+ Create</b> or <b>Rebuild all</b></span></div>`;
    return;
  }
  state.sheets.forEach((s, i) => {
    const row = document.createElement("div");
    row.className = "sheet";
    row.tabIndex = 0;
    row.setAttribute("role", "button");
    row.setAttribute("aria-current", i === state.index ? "true" : "false");
    row.innerHTML =
      `<div class="thumb"><img src="${s.file}" alt="" loading="lazy"></div>` +
      `<div class="txt"><span class="no">SHEET ${s.sheet_no || String(i + 1).padStart(2, "0")}</span>` +
      `<span class="nm">${title(s)}</span>` +
      `<span class="mt">${(s.pieces || []).length} PIECES · ${s.size || ""}</span></div>` +
      `<button class="del" title="Delete this sheet" aria-label="Delete ${title(s)}">✕</button>`;
    row.addEventListener("click", () => selectSheet(i));
    row.addEventListener("keydown", (e) => {
      if (e.key === "Enter" || e.key === " ") { e.preventDefault(); selectSheet(i); }
    });
    row.querySelector(".del").addEventListener("click", (e) => {
      e.stopPropagation();
      askDelete(i);
    });
    box.appendChild(row);
  });
}

const title = (s) => String(s.title || s.stem || "sheet").replace(/ — .*$/, "");

/* --------------------------------------------------------------- sheet -- */
async function selectSheet(i) {
  if (!state.sheets.length) return showEmpty();
  state.index = Math.max(0, Math.min(i, state.sheets.length - 1));
  const s = state.sheets[state.index];
  renderRail();
  $("#pTitle").textContent = title(s);
  $("#pSub").textContent = `SHEET ${s.sheet_no || ""} · ${s.size || ""} · ` +
    `${(s.pieces || []).length} PIECES`;
  $("#dlSvg").href = s.file;
  $("#dlDxf").href = s.dxf;
  $("#panelDelete").disabled = false;
  $("#panelLog").disabled = false;

  try {
    const res = await fetch(s.file + "?ts=" + Date.now(), { cache: "no-store" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    const text = (await res.text()).replace(/<\?xml[^>]*\?>/, "");
    const canvas = $("#canvas");
    canvas.innerHTML = text;
    const svg = canvas.querySelector("svg");
    if (!svg) throw new Error("no svg");

    const vb = (svg.getAttribute("viewBox") || "0 0 1900 1350").split(/\s+/).map(Number);
    state.w = vb[2] || s.width_mm || 1900;
    state.h = vb[3] || s.height_mm || 1350;
    svg.setAttribute("width", state.w);
    svg.setAttribute("height", state.h);
    svg.style.width = state.w + "px";
    svg.style.height = state.h + "px";

    $("#hudDim").textContent = `${state.w} × ${state.h} MM`;
    $("#hudPieces").textContent = `${(s.pieces || []).length} PIECES`;
    renderSpec(s);
    renderPieces(s);
    state.loaded = true;
    fit();
  } catch (err) {
    state.loaded = false;
    $("#canvas").innerHTML =
      `<div class="empty"><b>could not load this sheet</b>
        <span>${String((err && err.message) || err)}</span>
        <span>rebuild it from the <b>+ Create</b> menu</span></div>`;
  }
}

function showEmpty() {
  state.loaded = false;
  const idle = state.genState === "fail"
    ? `<b>FAILED VALIDATION</b>
       <span>nothing was emitted — the sheet did not reach 95 / 100</span>
       <span>open the log for the defect report, then generate again</span>`
    : `<b>IDLE — AWAITING GARMENT SELECTION</b>
       <span>no sheet is drafted on load: pick a garment, a size and a fabric</span>
       <span>then press <b>+ Create → Generate</b> (Step 2 gate, then Step 3)</span>`;
  $("#canvas").innerHTML = `<div class="empty idle">${idle}</div>`;
  $("#pTitle").textContent = "—";
  $("#pSub").textContent = "—";
  $("#kv").innerHTML = "";
  $("#pieces").innerHTML = "";
  $("#dlSvg").removeAttribute("href");
  $("#dlDxf").removeAttribute("href");
  $("#panelDelete").disabled = true;
  $("#panelLog").disabled = true;
  $("#hudDim").textContent = "—";
  $("#hudPieces").textContent = "0 PIECES";
  renderRail();
}

function renderSpec(s) {
  const rows = [
    ["SIZE", s.size || "—"],
    ["FABRIC", s.fabric || "—"],
    ["SHEET", `${s.width_mm || state.w} × ${s.height_mm || state.h} MM`],
    ["SCALE", "1:1 TRUE SIZE"],
    ["PIECES", String((s.pieces || []).length)],
    ["GENERATED", s.generated || "—"]
  ];
  $("#kv").innerHTML = rows.map(
    ([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join("");
}

function renderPieces(s) {
  const list = s.pieces || [];
  if (!list.length) {
    $("#pieces").innerHTML =
      `<tr><td style="color:#6d7682">run a build to list pieces</td></tr>`;
    return;
  }
  const head = `<tr><th>PIECE</th><th style="text-align:right">CUT / MATERIAL</th></tr>`;
  $("#pieces").innerHTML = head + list.map((p, i) =>
    `<tr data-i="${i}" class="prow" title="zoom to piece"><td>${p.name}</td>` +
    `<td class="spec">${p.spec}${p.material ? " / " + p.material : ""}</td></tr>`
  ).join("");
  $("#pieces").querySelectorAll("tr.prow").forEach((tr) => {
    tr.addEventListener("click", () => {
      const p = list[Number(tr.dataset.i)];
      $("#pieces").querySelectorAll("tr.prow").forEach((r) => r.classList.remove("sel"));
      tr.classList.add("sel");
      if (p && p.bbox) zoomToRect(p.bbox);
    });
  });
}

/* ------------------------------------------------------------ viewport -- */
const viewport = () => $("#viewport");

function apply() {
  $("#canvas").style.transform =
    `translate(${state.x.toFixed(2)}px, ${state.y.toFixed(2)}px) scale(${state.scale.toFixed(4)})`;
  $("#zoomPct").textContent = Math.round(state.scale * 100) + "%";
}

function fit() {
  if (!state.loaded) return;
  const vp = viewport().getBoundingClientRect();
  const k = Math.min((vp.width - 48) / state.w, (vp.height - 48) / state.h);
  state.scale = Math.max(0.05, Math.min(k, 4));
  state.x = (vp.width - state.w * state.scale) / 2;
  state.y = (vp.height - state.h * state.scale) / 2 + 10;
  apply();
}

function zoomToRect(b) {
  const [bx, by, bw, bh] = b;
  if (!bw || !bh) return;
  const vp = viewport().getBoundingClientRect();
  const k = Math.min((vp.width * 0.82) / bw, (vp.height * 0.82) / bh);
  state.scale = Math.max(0.06, Math.min(8, k));
  state.x = vp.width / 2 - (bx + bw / 2) * state.scale;
  state.y = vp.height / 2 - (by + bh / 2) * state.scale;
  apply();
}

function zoomAt(factor, cx, cy) {
  const rect = viewport().getBoundingClientRect();
  const px = (cx === undefined ? rect.width / 2 : cx - rect.left);
  const py = (cy === undefined ? rect.height / 2 : cy - rect.top);
  const next = Math.max(0.06, Math.min(12, state.scale * factor));
  const k = next / state.scale;
  state.x = px - (px - state.x) * k;
  state.y = py - (py - state.y) * k;
  state.scale = next;
  apply();
}

function wireViewport() {
  const vp = viewport();

  vp.addEventListener("wheel", (e) => {
    e.preventDefault();
    zoomAt(Math.exp(-e.deltaY * 0.0018), e.clientX, e.clientY);
  }, { passive: false });

  let last = null;
  vp.addEventListener("pointerdown", (e) => {
    if (e.button !== 0) return;
    last = { x: e.clientX, y: e.clientY };
    vp.classList.add("dragging");
    vp.setPointerCapture(e.pointerId);
  });
  vp.addEventListener("pointermove", (e) => {
    if (!last) return;
    state.x += e.clientX - last.x;
    state.y += e.clientY - last.y;
    last = { x: e.clientX, y: e.clientY };
    apply();
  });
  const end = (e) => {
    last = null;
    vp.classList.remove("dragging");
    if (e.pointerId !== undefined && vp.hasPointerCapture(e.pointerId))
      vp.releasePointerCapture(e.pointerId);
  };
  vp.addEventListener("pointerup", end);
  vp.addEventListener("pointercancel", end);
  vp.addEventListener("dblclick", (e) => zoomAt(1.7, e.clientX, e.clientY));

  $("#zoomIn").addEventListener("click", () => zoomAt(1.25));
  $("#zoomOut").addEventListener("click", () => zoomAt(1 / 1.25));
  $("#zoomFit").addEventListener("click", fit);
  window.addEventListener("resize", debounce(fit, 150));

  document.addEventListener("keydown", (e) => {
    if (e.metaKey || e.ctrlKey || e.altKey) return;
    if ($("#modal2d") && $("#modal2d").classList.contains("open")) return;
    if ($("#catalog").classList.contains("open")) {
      if (e.key === "Escape") closeCatalog();
      return;
    }
    if ($("#confirm").classList.contains("open")) {
      if (e.key === "Escape") $("#confirmNo").click();
      return;
    }
    const k = e.key;
    if (k === "0" || k === "f" || k === "F") { fit(); }
    else if (k === "+" || k === "=") { zoomAt(1.25); }
    else if (k === "-" || k === "_") { zoomAt(1 / 1.25); }
    else if (k === "b" || k === "B") { runBuild("all"); }
    else if (k === "c" || k === "C") { openCatalog(); }
    else if (k === "v" || k === "V") { open2d(); }
    else if (k === "Escape") { closeCatalog(); }
    else if (k === "ArrowLeft") { state.x += 60; apply(); }
    else if (k === "ArrowRight") { state.x -= 60; apply(); }
    else if (k === "ArrowUp") { state.y += 60; apply(); }
    else if (k === "ArrowDown") { state.y -= 60; apply(); }
  });
}

function debounce(fn, t) {
  let id;
  return (...a) => { clearTimeout(id); id = setTimeout(() => fn(...a), t); };
}

/* -------------------------------------------------------------- layers -- */
function buildChips() {
  const box = $("#layers");
  box.innerHTML = "";
  LAYERS.forEach((l) => {
    const b = document.createElement("button");
    b.className = "chip";
    b.dataset.layer = l.id;
    b.setAttribute("aria-pressed", "true");
    b.innerHTML = `<span class="dot" style="background:${l.color}"></span>${l.label}`;
    b.addEventListener("click", () => {
      const on = b.getAttribute("aria-pressed") === "true";
      b.setAttribute("aria-pressed", on ? "false" : "true");
      $("#stage").classList.toggle("hide-" + l.id, on);
    });
    box.appendChild(b);
  });
}

/* -------------------------------------------------------------- chrome -- */
function wireChrome() {
  const create = $("#createBtn");
  create.addEventListener("click", () => {
    if (!state.api) {
      toast("CATALOG NEEDS THE DEV SERVER — python3 scripts/serve.py");
      return;
    }
    openCatalog();
  });
  $("#buildAllBtn").addEventListener("click", () => runBuild("all"));
  $("#panelDelete").addEventListener("click", () => askDelete());
  $("#panelLog").addEventListener("click", copySheetLog);
  $("#logCopy").addEventListener("click", copyOpenLog);
  $("#deleteAllBtn").addEventListener("click", () => askDeleteAll());
  $("#view2dBtn").addEventListener("click", open2d);
  $("#panel2d").addEventListener("click", open2d);
}

/* front & back technical flats of the sheet on screen */
function open2d() {
  const s = state.sheets[state.index];
  if (!s) { toast(GEN.IDLE); return; }
  if (!window.flat2d) { toast("FLAT VIEWER NOT LOADED"); return; }
  window.flat2d.open(s);
}

function setBusy(on, label) {
  state.busy = on;
  const btn = $("#createBtn");
  btn.disabled = on;
  btn.innerHTML = on
    ? `<span class="spin"></span> Building ${label ? "· " + label : ""}`
    : `<span class="plus">+</span> Create`;
}

/* --------------------------------------------------------------- build -- */
/* copy to clipboard — clipboard API when allowed, execCommand as the fallback */
async function copyText(text) {
  const body = String(text || "");
  if (!body.trim()) return false;
  try {
    if (navigator.clipboard && navigator.clipboard.writeText) {
      await navigator.clipboard.writeText(body);
      return true;
    }
  } catch (err) { /* fall through to the textarea copy */ }
  try {
    const ta = document.createElement("textarea");
    ta.value = body;
    ta.setAttribute("readonly", "");
    ta.style.position = "fixed";
    ta.style.top = "-1000px";
    ta.style.left = "0";
    ta.style.opacity = "0";
    document.body.appendChild(ta);
    try { ta.focus(); } catch (e) { /* no-op */ }
    ta.select();
    try { ta.setSelectionRange(0, body.length); } catch (e) { /* no-op */ }
    const ok = document.execCommand && document.execCommand("copy");
    document.body.removeChild(ta);
    return !!ok;
  } catch (err) {
    return false;
  }
}

function logLineCount(text) {
  return String(text || "").split("\n").filter((l) => l.trim()).length;
}

/* the log drawer's COPY button: whatever the drawer is showing, in full */
async function copyOpenLog() {
  const text = state.logText || ($("#logBody").textContent || "");
  const ok = await copyText(text);
  toast(ok
    ? `LOG COPIED · ${logLineCount(text)} LINES`
    : "COULD NOT COPY — SELECT THE TEXT MANUALLY");
  return ok;
}

/* the sheet panel's COPY button: the full validation log of *this* garment */
async function copySheetLog() {
  const s = state.sheets[state.index];
  if (!s) { toast(GEN.IDLE); return false; }
  if (!state.api) { toast("DETAILED LOG NEEDS THE DEV SERVER"); return false; }
  try {
    const res = await fetch(`/api/log/${encodeURIComponent(s.stem)}`,
      { cache: "no-store" });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.ok) {
      toast("NO VALIDATION LOG FOR THIS SHEET — regenerate it to create one");
      return false;
    }
    const ok = await copyText(data.text);
    toast(ok ? `DETAILED LOG COPIED · ${logLineCount(data.text)} LINES`
      : "COULD NOT COPY — OPEN THE LOG INSTEAD");
    return ok;
  } catch (err) {
    toast("DETAILED LOG NEEDS THE DEV SERVER");
    return false;
  }
}

function openLog(stateText, body, time) {
  $("#logState").textContent = stateText;
  $("#logState").className =
    stateText.indexOf("OK") >= 0 ? "ok" : (stateText.indexOf("FAIL") >= 0 ? "fail" : "");
  $("#logBody").textContent = body || "";
  state.logText = body || "";
  if (time !== undefined) $("#logTime").textContent = time;
  $("#log").classList.add("open");
}

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast._id);
  toast._id = setTimeout(() => t.classList.remove("show"), 2800);
}

const STATIC_HELP = "This page is being served without the API.\n\n" +
  "Restart it with the dev server to create / delete sheets from the browser:\n\n" +
  "    python3 scripts/serve.py\n\n" +
  "…or from a terminal:\n\n" +
  "    python3 scripts/build_all.py\n";

async function runBuild(target, extra) {
  if (state.busy) return;
  target = target || "all";
  const label = extra && extra.garment ? extra.garment : (TARGETS[target] || target);
  setBusy(true, label);
  openLog("BUILDING…", `building ${label.toLowerCase()} …`, "");
  try {
    const res = await fetch("/api/build", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(Object.assign({ target }, extra || {}))
    });
    if (!res.ok && res.status !== 400) throw new Error("HTTP " + res.status);
    const data = await res.json();
    const body = (data.log || "").trim() || "(no output)";
    if (data.ok) {
      openLog("BUILD OK", body, data.seconds + " S");
      await loadManifest();
      let want = state.index;
      if (data.stem) {
        want = state.sheets.findIndex((s) => s.stem === data.stem);
      } else if (target !== "all") {
        want = state.sheets.findIndex((s) =>
          String(s.stem || "").toLowerCase().includes(target));
      }
      await selectSheet(want >= 0 ? want : 0);
      toast(data.stem
        ? `${String(data.garment || "").toUpperCase()} · ${data.size} · READY`
        : `${data.sheet_count} SHEETS · ${data.piece_count} PIECES READY`);
    } else {
      openLog("BUILD FAILED", body, data.seconds + " S");
      toast("BUILD FAILED — SEE LOG");
    }
  } catch (err) {
    openLog("STATIC MODE", STATIC_HELP +
      "\n(" + ((err && err.message) || err) + ")", "");
    toast("STATIC MODE — RUN python3 scripts/serve.py");
  } finally {
    setBusy(false);
  }
}

/* ------------------------------------- on-demand generation (both gates) -- */
async function runGenerate(req) {
  if (state.busy) return;
  if (!req || !req.garment) { toast(GEN.IDLE); return; }
  const label = `${String(req.garment).toUpperCase()} · ${req.size || "—"}` +
    (req.fabric ? ` · ${String(req.fabric).toUpperCase()}` : "");
  setBusy(true, req.garment);
  setGenState("run", label);
  openLog(GEN.RUN, `step 2  drafting a fresh master 2D sheet for ${label}\n` +
    "        then the web-referenced accuracy validator scores it 0-100…", "");
  const slow = setTimeout(() => {
    if (state.busy) setGenState("retry", label + " · defect loop running");
  }, 1200);
  try {
    const res = await fetch("/api/generate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req)
    });
    const data = await res.json().catch(() => ({}));
    const body = (data.log || data.error || "").trim() || "(no output)";
    if (data.ok && data.stem) {
      const detail = [
        `S2 ${data.step2_score}/100`,
        `S3 ${data.step3_score}/100`,
        `brain ${(data.brain_score !== undefined && data.brain_score !== null)
          ? data.brain_score + "/100" : "—"}`,
        data.brain_engine || ""
      ].filter(Boolean).join(" · ");
      setGenState("pass", detail);
      openLog(GEN.PASS + "  ·  " + data.seconds + " S", data.detail_log || body,
        `deterministic ${data.deterministic_score}/100 · pre-check ` +
        `${data.precheck_score}/100 · brain ${data.brain_score}/100` +
        (data.brain_engine ? ` (${data.brain_engine})` : ""));
      await loadManifest();
      const want = state.sheets.findIndex((s) => s.stem === data.stem);
      if (want >= 0) await selectSheet(want);
      toast(`${String(data.garment || "").toUpperCase()} · ${data.size} · ` +
        `PASSED ${data.score}/100`);
      if (data.flat) toast2dReady(data);
    } else {
      setGenState("fail", `${label} · ${data.score || 0}/100 · `
        + `${(data.brain_defects || []).length} brain defect(s)`);
      openLog(GEN.FAIL + "  ·  " + (data.seconds || 0) + " S",
        data.detail_log || body, "");
      await loadManifest();
      if (!state.sheets.length) showEmpty();
      toast(`${GEN.FAIL} — SEE LOG`);
    }
  } catch (err) {
    setGenState("fail", String((err && err.message) || err));
    openLog(GEN.FAIL, STATIC_HELP + "\n(" + ((err && err.message) || err) + ")", "");
    toast("GENERATION NEEDS THE DEV SERVER — python3 scripts/serve.py");
  } finally {
    clearTimeout(slow);
    setBusy(false);
  }
}

function toast2dReady(data) {
  const s = state.sheets[state.index];
  if (s && data.flat) s.flat = data.flat;
}

/* -------------------------------------------------- catalog picker ----- */
async function loadCatalog() {
  try {
    const res = await fetch("/api/catalog", { cache: "no-store" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    picker.data = await res.json();
    const first = picker.data.audiences[0];
    if (first) {
      picker.audience = first.id;
      picker.category = first.categories[0].id;
      picker.size = (picker.data.default_size || {})[picker.audience] ||
        ((picker.data.sizes || {})[picker.audience] || [null])[0];
    }
  } catch (e) {
    picker.data = null;
  }
}

const audOf = () => (picker.data.audiences || []).find((a) => a.id === picker.audience) ||
  { id: "", label: "", categories: [] };
const catOf = () => (audOf().categories || []).find((c) => c.id === picker.category) ||
  { id: "", label: "", garments: [] };

/* quick-pick chips only *select* a garment — generation needs size + Generate */
const QUICK = { shirt: "Oxford Shirt", jeans: "Jeans", hoodie: "Pullover Hoodie" };

function preselect(garment) {
  const d = picker.data;
  if (!d) return false;
  for (const a of d.audiences || []) {
    for (const c of a.categories || []) {
      if ((c.garments || []).indexOf(garment) >= 0) {
        picker.audience = a.id;
        picker.category = c.id;
        picker.garment = garment;
        const sizes = (d.sizes || {})[a.id] || [];
        if (sizes.indexOf(picker.size) < 0) {
          picker.size = (d.default_size || {})[a.id] || sizes[0] || null;
        }
        return true;
      }
    }
  }
  return false;
}

function openCatalog() {
  if (!picker.data) { toast("CATALOG NEEDS THE DEV SERVER"); return; }
  $("#catalog").classList.add("open");
  $("#catSearch").value = "";
  picker.coll = "";
  renderPicker();
  $("#catSearch").focus();
}

function closeCatalog() { $("#catalog").classList.remove("open"); }

function renderPicker() {
  const d = picker.data;
  $("#catAudience").innerHTML = d.audiences.map((a) =>
    `<button class="seg-btn${a.id === picker.audience ? " on" : ""}" data-aud="${a.id}">${a.label}</button>`
  ).join("");
  $("#catAudience").querySelectorAll("[data-aud]").forEach((b) =>
    b.addEventListener("click", () => {
      picker.audience = b.dataset.aud;
      picker.category = (audOf().categories[0] || {}).id;
      picker.garment = null;
      picker.size = (d.default_size || {})[picker.audience] ||
        ((d.sizes || {})[picker.audience] || [null])[0];
      renderPicker();
    }));

  $("#catCategory").innerHTML = audOf().categories.map((c) =>
    `<button class="seg-btn${c.id === picker.category ? " on" : ""}" data-cat="${c.id}">${c.label}</button>`
  ).join("");
  $("#catCategory").querySelectorAll("[data-cat]").forEach((b) =>
    b.addEventListener("click", () => {
      picker.category = b.dataset.cat;
      picker.garment = null;
      renderPicker();
    }));

  const colls = d.collection_names || [];
  const collBox = $("#catColl");
  collBox.hidden = !colls.length;
  collBox.innerHTML = [""].concat(colls).map((c) =>
    `<button class="seg-btn${c === picker.coll ? " on" : ""}" data-coll="${c}">${c || "All origins"}</button>`
  ).join("");
  collBox.querySelectorAll("[data-coll]").forEach((b) =>
    b.addEventListener("click", () => {
      picker.coll = b.dataset.coll;
      renderPicker();
    }));

  const sizes = (d.sizes || {})[picker.audience] || [];
  if (sizes.indexOf(picker.size) < 0) picker.size = sizes[0] || null;
  $("#catSize").innerHTML = sizes.map((sz) =>
    `<option${sz === picker.size ? " selected" : ""}>${sz}</option>`).join("");

  const fabrics = d.fabrics || [];
  if (typeof picker.fabric !== "string") picker.fabric = "";
  $("#catFabric").innerHTML =
    [`<option value="">AUTO — garment default</option>`].concat(
      fabrics.map((f) =>
        `<option value="${f}"${f === picker.fabric ? " selected" : ""}>${f}</option>`)
    ).join("");

  renderGarments();
}

function renderGarments() {
  const q = ($("#catSearch").value || "").trim().toLowerCase();
  const cat = catOf();
  const tags = (picker.data && picker.data.collections) || {};
  const scope = (g) => !picker.coll || q || tags[g] === picker.coll;
  const items = (cat.garments || []).filter((g) => scope(g) &&
    (!q || g.toLowerCase().includes(q)));
  const box = $("#catList");
  box.innerHTML = items.length
    ? items.map((g) =>
      `<button class="garm${g === picker.garment ? " on" : ""}" data-g="${g}">${g}</button>`
    ).join("")
    : `<div class="pk-none">no garment matches “${q}”</div>`;
  box.querySelectorAll("[data-g]").forEach((b) =>
    b.addEventListener("click", () => {
      picker.garment = b.dataset.g;
      box.querySelectorAll(".garm").forEach((x) => x.classList.remove("on"));
      b.classList.add("on");
      $("#catGenerate").disabled = false;
    }));
  $("#catMeta").textContent =
    `${items.length} / ${(cat.garments || []).length} ` +
    `${audOf().label} ${cat.label}` +
    `${picker.coll && !q ? " · " + picker.coll : ""} · ${picker.size || "—"}`;
  $("#catGenerate").disabled = !picker.garment;
}

async function generateFromCatalog() {
  if (!picker.garment) { toast(GEN.IDLE); return; }
  if (!picker.size) { toast("PICK A SIZE FIRST"); return; }
  const req = {
    garment: picker.garment,
    audience: picker.audience,
    category: picker.category,
    size: picker.size,
    fabric: picker.fabric || undefined
  };
  closeCatalog();
  await runGenerate(req);
}

function wireCatalog() {
  $("#catClose").addEventListener("click", closeCatalog);
  $("#catalog").addEventListener("click", (e) => {
    if (e.target === $("#catalog")) closeCatalog();
  });
  $("#catSearch").addEventListener("input", renderGarments);
  $("#catSize").addEventListener("change", (e) => {
    picker.size = e.target.value;
    renderGarments();
  });
  $("#catFabric").addEventListener("change", (e) => {
    picker.fabric = e.target.value;
  });
  $("#catGenerate").addEventListener("click", generateFromCatalog);
  document.querySelectorAll("#catQuick .pk-q").forEach((b) =>
    b.addEventListener("click", () => {
      const want = QUICK[b.dataset.target];
      if (!want) { openCatalog(); return; }
      preselect(want);
      openCatalog();
      renderPicker();
    }));
}

/* -------------------------------------------------------------- delete -- */
function confirmDialog(text) {
  return new Promise((resolve) => {
    const modal = $("#confirm");
    $("#confirmText").textContent = text;
    modal.classList.add("open");
    const finish = (value) => {
      modal.classList.remove("open");
      $("#confirmYes").removeEventListener("click", yes);
      $("#confirmNo").removeEventListener("click", no);
      modal.removeEventListener("click", backdrop);
      resolve(value);
    };
    const yes = () => finish(true);
    const no = () => finish(false);
    const backdrop = (e) => { if (e.target === modal) finish(false); };
    $("#confirmYes").addEventListener("click", yes);
    $("#confirmNo").addEventListener("click", no);
    modal.addEventListener("click", backdrop);
    $("#confirmYes").focus();
  });
}

function askDelete(index) {
  const i = (index === undefined) ? state.index : index;
  const s = state.sheets[i];
  if (!s) { toast(GEN.IDLE); return; }
  confirmDialog(`“${title(s)}” will be removed from patterns/ — ${s.file}, ` +
    `${s.dxf} and its metadata. It can be rebuilt at any time from the Create menu.`)
    .then((yes) => { if (yes) deleteSheet(i); });
}

function askDeleteAll() {
  const n = state.sheets.length;
  if (!n) { toast("NOTHING TO DELETE"); return; }
  const files = n * 3;
  confirmDialog(`Every sheet in patterns/ will be removed — ${n} sheet${n === 1 ? "" : "s"}, ` +
    `${files} files (SVG + DXF + metadata). Rebuild them any time with Rebuild all.`)
    .then((yes) => { if (yes) deleteAllSheets(); });
}

async function deleteAllSheets() {
  const btn = $("#deleteAllBtn");
  btn.disabled = true;
  try {
    const res = await fetch("/api/sheets", { method: "DELETE" });
    const data = await res.json();
    if (!res.ok || !data.ok) throw new Error(data.error || ("HTTP " + res.status));
    await loadManifest();
    showEmpty();
    toast(`${data.count || 0} FILES DELETED · 0 SHEETS`);
    openLog("ALL SHEETS DELETED",
      "patterns/ is empty.\n\nRebuild everything with the header button:\n" +
      "    Rebuild all        (or: + Create → Quick → All sheets)\n" +
      "or from a terminal:\n    python3 scripts/build_all.py", "");
  } catch (err) {
    openLog("DELETE FAILED", STATIC_HELP + "\n(" + ((err && err.message) || err) + ")", "");
    toast("DELETE NEEDS THE DEV SERVER — python3 scripts/serve.py");
  } finally {
    renderRail();
  }
}

async function deleteSheet(i) {
  const s = state.sheets[i];
  if (!s) return;
  try {
    const res = await fetch("/api/sheets/" + encodeURIComponent(s.stem), { method: "DELETE" });
    const data = await res.json().catch(() => ({}));
    if (!res.ok || !data.ok) throw new Error(data.error || ("HTTP " + res.status));
    await loadManifest();
    if (state.sheets.length) {
      await selectSheet(Math.min(i, state.sheets.length - 1));
    } else {
      showEmpty();
    }
    toast(`DELETED ${s.stem}`);
    if ((data.sheet_count || 0) === 0) {
      openLog("ALL SHEETS DELETED",
        "patterns/ is empty.\n\nRebuild everything from the + Create menu:\n" +
        "    + Create → All sheets\n\nor from a terminal:\n" +
        "    python3 scripts/build_all.py", "");
    }
  } catch (err) {
    openLog("DELETE FAILED", STATIC_HELP + "\n(" + ((err && err.message) || err) + ")", "");
    toast("DELETE NEEDS THE DEV SERVER — python3 scripts/serve.py");
  }
}

/* ---------------------------------------------------------------- boot -- */
async function boot() {
  buildChips();
  wireViewport();
  wireChrome();
  wireCatalog();
  $("#printBtn").addEventListener("click", () => window.print());
  $("#logClose").addEventListener("click", () => $("#log").classList.remove("open"));

  try {
    const r = await fetch("/api/health", { cache: "no-store" });
    state.api = r.ok;
  } catch (e) {
    state.api = false;
  }
  if (!state.api) {
    $("#createBtn").title = "Static mode — build with: python3 scripts/build_all.py";
  }

  // nothing is drafted on load: no manifest replay, no cached sheet, no
  // default pattern — the board stays idle until a garment is chosen
  setGenState("idle", "pick garment · size · fabric, then Generate");
  await loadCatalog();
  state.sheets = [];
  state.index = 0;
  paintHead();
  showEmpty();
  apply();
}

boot();
