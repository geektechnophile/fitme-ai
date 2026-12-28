/* fitme-ai · pattern sheet viewer ---------------------------------------
   Loads patterns/manifest.json, inlines each SVG (so line conventions can be
   toggled with CSS), and offers zoom / pan / print / regenerate. */

const $ = (sel) => document.querySelector(sel);

const FALLBACK = {
  sheets: [
    { stem: "01_mens_oxford_shirt_M", title: "Men's Classic Oxford Shirt",
      file: "01_mens_oxford_shirt_M.svg", dxf: "01_mens_oxford_shirt_M.dxf",
      width_mm: 1900, height_mm: 1350, sheet_no: "01 / 03", size: "M / EU 50",
      pieces: [] },
    { stem: "02_mens_5pocket_jeans_W32", title: "Men's 5-Pocket Denim Jeans",
      file: "02_mens_5pocket_jeans_W32.svg", dxf: "02_mens_5pocket_jeans_W32.dxf",
      width_mm: 2000, height_mm: 1450, sheet_no: "02 / 03", size: "W32 / L32",
      pieces: [] },
    { stem: "03_mens_pullover_hoodie_M", title: "Men's Pullover Hoodie",
      file: "03_mens_pullover_hoodie_M.svg", dxf: "03_mens_pullover_hoodie_M.dxf",
      width_mm: 2000, height_mm: 1300, sheet_no: "03 / 03", size: "M / EU 50",
      pieces: [] }
  ]
};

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

const state = {
  sheets: [], index: 0, scale: 1, x: 0, y: 0,
  w: 1900, h: 1350, api: false, dragging: false, loaded: false
};

/* ---------------------------------------------------------------- data -- */
async function loadManifest() {
  try {
    const res = await fetch("manifest.json?ts=" + Date.now(), { cache: "no-store" });
    if (!res.ok) throw new Error(res.status);
    const data = await res.json();
    if (!data.sheets || !data.sheets.length) throw new Error("empty");
    state.sheets = data.sheets;
    const pieces = data.piece_count ||
      data.sheets.reduce((n, s) => n + (s.pieces ? s.pieces.length : 0), 0);
    $("#headSub").textContent =
      `${data.sheets.length} SHEETS · ${pieces} PIECES · 1:1 VECTOR · SVG + DXF`;
  } catch (e) {
    state.sheets = FALLBACK.sheets;
    $("#headSub").textContent = "3 SHEETS · 29 PIECES · 1:1 VECTOR (STATIC)";
  }
  renderRail();
}

function renderRail() {
  const box = $("#sheetList");
  box.innerHTML = "";
  state.sheets.forEach((s, i) => {
    const b = document.createElement("button");
    b.className = "sheet";
    b.setAttribute("aria-current", i === state.index ? "true" : "false");
    b.innerHTML =
      `<div class="thumb"><img src="${s.file}" alt="" loading="lazy"></div>` +
      `<div class="txt"><span class="no">SHEET ${s.sheet_no || String(i + 1).padStart(2, "0")}</span>` +
      `<span class="nm">${s.title.replace(/ — .*$/, "")}</span>` +
      `<span class="mt">${(s.pieces || []).length} PIECES · ${s.size || ""}</span></div>`;
    b.addEventListener("click", () => selectSheet(i));
    box.appendChild(b);
  });
}

/* --------------------------------------------------------------- sheet -- */
async function selectSheet(i) {
  state.index = i;
  const s = state.sheets[i];
  renderRail();
  $("#pTitle").textContent = s.title.replace(/ — .*$/, "");
  $("#pSub").textContent = `SHEET ${s.sheet_no || ""} · ${s.size || ""} · ` +
    `${(s.pieces || []).length} PIECES`;
  $("#dlSvg").href = s.file;
  $("#dlDxf").href = s.dxf;

  try {
    const res = await fetch(s.file + "?ts=" + Date.now(), { cache: "no-store" });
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
    canvasFail(err);
  }
}

function canvasFail(err) {
  $("#canvas").innerHTML =
    `<div style="padding:40px;font:11px/1.8 'DejaVu Sans Mono',monospace;color:#6d7682">
       could not load the sheet<br>${String(err && err.message || err)}<br><br>
       build it first: <b>python3 scripts/build_all.py</b></div>`;
}

function renderSpec(s) {
  const rows = [
    ["SIZE", s.size || "—"],
    ["FABRIC", s.fabric || "—"],
    ["SHEET", `${s.width_mm || state.w} × ${s.height_mm || state.h} MM`],
    ["SCALE", "1:1 TRUE SIZE"],
    ["PIECES", String((s.pieces || []).length)],
    ["GENERATED", (s.generated || "").replace("T", " ").replace("Z", " UTC")]
  ];
  $("#kv").innerHTML = rows.map(
    ([k, v]) => `<tr><td>${k}</td><td>${v}</td></tr>`).join("");
}

function renderPieces(s) {
  const list = s.pieces || [];
  if (!list.length) {
    $("#pieces").innerHTML =
      `<tr><td colspan="2" style="color:#6d7682">run the build to list pieces</td></tr>`;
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
    state.dragging = true;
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
    state.dragging = false;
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
    const k = e.key;
    if (k === "0" || k === "f" || k === "F") { fit(); }
    else if (k === "+" || k === "=") { zoomAt(1.25); }
    else if (k === "-" || k === "_") { zoomAt(1 / 1.25); }
    else if (k === "b" || k === "B") { build(); }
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

/* --------------------------------------------------------------- build -- */
function openLog(stateText, body, time) {
  $("#logState").textContent = stateText;
  $("#logState").className =
    stateText.indexOf("OK") >= 0 ? "ok" : (stateText.indexOf("FAIL") >= 0 ? "fail" : "");
  $("#logBody").textContent = body || "";
  if (time !== undefined) $("#logTime").textContent = time;
  $("#log").classList.add("open");
}

function toast(msg) {
  const t = $("#toast");
  t.textContent = msg;
  t.classList.add("show");
  clearTimeout(toast._id);
  toast._id = setTimeout(() => t.classList.remove("show"), 2600);
}

async function build() {
  const btn = $("#buildBtn");
  btn.disabled = true;
  btn.textContent = "Generating…";
  openLog("BUILDING…", "running scripts/build_all.py …", "");
  try {
    const res = await fetch("/api/build", { method: "POST" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    const data = await res.json();
    const body = (data.log || "").trim() || "(no output)";
    if (data.ok) {
      openLog("BUILD OK", body, data.seconds + " S");
      await loadManifest();
      const cur = Math.min(state.index, state.sheets.length - 1);
      await selectSheet(cur);
      toast(`${state.sheets.length} SHEETS · ${data.sheets.reduce((n, s) => n + s.pieces.length, 0)} PIECES REBUILT`);
    } else {
      openLog("BUILD FAILED", body, data.seconds + " S");
      toast("BUILD FAILED — SEE LOG");
    }
  } catch (err) {
    openLog("STATIC MODE", "This page is being served without the API.\n\n" +
      "Restart it with the dev server to build from the browser:\n\n" +
      "    python3 scripts/serve.py\n\n" +
      "…or build from a terminal:\n\n" +
      "    python3 scripts/build_all.py\n\n" +
      "(" + (err && err.message ? err.message : err) + ")", "");
    toast("STATIC MODE — RUN python3 scripts/serve.py");
  } finally {
    btn.disabled = false;
    btn.textContent = "Generate all";
  }
}

/* ---------------------------------------------------------------- boot -- */
async function boot() {
  buildChips();
  wireViewport();
  $("#buildBtn").addEventListener("click", build);
  $("#printBtn").addEventListener("click", () => window.print());
  $("#logClose").addEventListener("click", () => $("#log").classList.remove("open"));

  try {
    const r = await fetch("/api/health", { cache: "no-store" });
    state.api = r.ok;
  } catch (e) {
    state.api = false;
  }
  if (!state.api) $("#buildBtn").title =
    "Static mode — build with: python3 scripts/build_all.py";

  await loadManifest();
  await selectSheet(0);
  apply();
}

boot();
