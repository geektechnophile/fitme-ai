/* FitMe AI — the thin mobile client (Sprint 10, refined Sprints 18–19).
   Screens: base, video capture, outfit photo, virtual fitting, jobs, outputs, assets.
   Zero ML/3D compute runs here: every number, mesh and frame is produced on the local
   server through /api. This file only fetches, uploads and renders results. */

const $ = (id) => document.getElementById(id);
const esc = (v) => String(v ?? "").replace(/[&<>"']/g,
  (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const api = async (path, options) => {
  const r = await fetch(path, options);
  const text = await r.text();
  let data;
  try { data = JSON.parse(text); } catch { data = { raw: text }; }
  if (!r.ok) throw new Error(data.error || `${r.status} ${path}`);
  return data;
};

/* ---------------------------------------------------------------- screens */
const ALERT_SCREENS = ["base", "video", "outfit", "fit"];

document.querySelectorAll("body > nav button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("body > nav button").forEach((x) => x.classList.remove("active"));
  document.querySelectorAll(".screen").forEach((x) => x.classList.remove("active"));
  b.classList.add("active");
  $(`screen-${b.dataset.screen}`).classList.add("active");
  if (b.dataset.screen === "jobs") refreshJobs();
  if (b.dataset.screen === "outputs") refreshOutputs();
  if (b.dataset.screen === "assets") refreshAssets();
  if (b.dataset.screen === "fit") refreshFitSelectors();
  renderAlert();
}));

async function health() {
  try {
    const h = await api("/api/health");
    $("health").className = "dot ok";
    $("health").title = `server ok — ${h.queued} queued, ${h.running} running`;
  } catch { $("health").className = "dot bad"; }
}
health();
setInterval(health, 15000);

const say = (id, message, obj) => {
  $(id).textContent = typeof message === "string"
    ? message + (obj ? "\n" + JSON.stringify(obj, null, 1) : "")
    : JSON.stringify(message, null, 1);
};

/* ---------------------------------------------------------------- alert bar */
/* The bottom bar speaks only when something needs a look (a failed start, a job that
   needs review or broke). It shows on Base, Video, Outfit and Fit — nowhere else, and
   never with an empty message. */
let alertState = null;   // {text, jobId}

function raiseAlert(text, jobId = null) {
  const clean = String(text ?? "").trim();
  if (!clean) return;                       // an empty alert is no alert at all
  alertState = { text: clean, jobId };
  renderAlert();
}

function renderAlert() {
  const active = (document.querySelector("body > nav button.active") || {}).dataset || {};
  const show = !!alertState && !!alertState.text && ALERT_SCREENS.includes(active.screen);
  $("alert-bar").classList.toggle("hidden", !show);
  if (show) {
    $("alert-text").textContent = alertState.text;
    $("alert-open").hidden = !alertState.jobId;
  }
}
$("alert-close").addEventListener("click", () => { alertState = null; renderAlert(); });
$("alert-open").addEventListener("click", () => { if (alertState && alertState.jobId) openLog(alertState.jobId); });

async function upload(file) {
  const r = await api(`/api/uploads?name=${encodeURIComponent(file.name)}`, {
    method: "POST", body: file,
    headers: { "Content-Type": "application/octet-stream" },
  });
  return r.upload;
}

/* the API takes kilograms; the form may show pounds */
function weightKg() {
  const w = Number($("base-weight").value);
  return $("base-weight-unit").value === "lb" ? w * 0.45359237 : w;
}

const FINAL_ALERT = { NEEDS_REVIEW: "needs a look", BROKE: "stopped with an error", REFUSED: "was refused" };

function follow(jobId, outId, label = "the job") {
  say(outId, `job started — watching its progress…`);
  const es = new EventSource(`/api/jobs/${jobId}/events`);
  es.onmessage = (e) => {
    const ev = JSON.parse(e.data);
    say(outId, `${ev.status}  ${ev.detail || ""}`);
    if (["DONE", "NEEDS_REVIEW", "REFUSED", "BROKE"].includes(ev.status)) {
      es.close();
      api(`/api/jobs/${jobId}`).then((j) => {
        say(outId, `finished: ${j.status}`, { artifacts: j.artifacts });
        if (FINAL_ALERT[ev.status]) {
          raiseAlert(`${label} ${FINAL_ALERT[ev.status]} — open its log for the plain-words reason`, jobId);
        }
      });
    }
  };
  es.onerror = () => es.close();
}

/* ---------------------------------------------------------------- base */
$("base-confirm").addEventListener("click", async () => {
  const btn = $("base-confirm");
  const body = {
    sex: $("base-sex").value,
    age: Number($("base-age").value),
    height: Number($("base-height").value),
  };
  if ($("base-unit").value === "in") body.height = body.height * 2.54; // the API takes cm
  if ($("base-weight").value) body.weight = Math.round(weightKg() * 10) / 10;
  btn.disabled = true;
  btn.textContent = "Building…";
  $("base-note").textContent = "";
  try {
    say("base-result", "building Output 1 …");
    const a = await api("/api/avatars", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    say("base-result", "your avatar is ready", { artifacts: a.artifacts });
    // the base unit is complete: the button stays disabled so the same unit is not
    // built twice by accident (owner, 24 Dec)
    btn.textContent = "Avatar built ✓";
    btn.title = "Output 1 is built — this unit is complete.";
    $("base-note").textContent = "Output 1 is ready. Fit an outfit on the Fit tab.";
  } catch (e) {
    btn.disabled = false;
    btn.textContent = "Build my avatar (Output 1)";
    say("base-result", `could not build: ${e.message}`);
    raiseAlert(`the avatar could not be built: ${e.message}`);
  }
});

/* ---------------------------------------------------------------- video */
$("video-file").addEventListener("change", () => {
  const f = $("video-file").files[0];
  $("video-file-label").textContent = f ? f.name : "Tap to choose a capture video (mp4 / mov)";
});
$("video-start").addEventListener("click", async () => {
  const f = $("video-file").files[0];
  if (!f) return say("video-result", "choose a capture video first");
  try {
    say("video-result", "uploading…");
    const path = await upload(f);
    const req = {
      workflow: "A", video: path,
      height: Number($("base-height").value),
      height_unit: "cm",
      body_base: $("base-sex").value,
      age: Number($("base-age").value),
    };
    if ($("base-weight").value) req.weight = Math.round(weightKg() * 10) / 10;
    const run = await api("/api/agent/run", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
    });
    follow(run.job_id, "video-result", "the video measuring");
  } catch (e) {
    say("video-result", `could not start: ${e.message}`);
    raiseAlert(`the video could not be started: ${e.message}`);
  }
});

/* ---------------------------------------------------------------- outfit */
$("outfit-front").addEventListener("change", () => {
  const f = $("outfit-front").files[0];
  $("outfit-front-label").textContent = f ? f.name : "Tap to take or choose the front";
});
$("outfit-back").addEventListener("change", () => {
  const f = $("outfit-back").files[0];
  $("outfit-back-label").textContent = f ? f.name : "Tap to take or choose the back";
});
$("outfit-start").addEventListener("click", async () => {
  const front = $("outfit-front").files[0];
  if (!front) return say("outfit-result", "choose a front photo first");
  try {
    say("outfit-result", "uploading…");
    const req = {
      workflow: "B", front: await upload(front),
      sex: $("base-sex").value,
      name: $("outfit-name").value || undefined,
    };
    if ($("outfit-back").files[0]) req.back = await upload($("outfit-back").files[0]);
    const run = await api("/api/agent/run", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
    });
    follow(run.job_id, "outfit-result", "the outfit build");
  } catch (e) {
    say("outfit-result", `could not start: ${e.message}`);
    raiseAlert(`the outfit could not be started: ${e.message}`);
  }
});

/* ---------------------------------------------------------------- fit */
/* Each selector loads on its own and always reports its state — a silent empty
   dropdown is never acceptable. `fitPreset` (from "Fit outfits on this avatar")
   selects the avatar once the list arrives. */
let fitPreset = null;
let fitGalleryCache = [];
let fitAvatarsCache = [];
let fitPreviewToken = 0;
const WALK_FRESH = "__new__";   // the default: generate a walk for this avatar, not a cached one

function fitAvatarOptions(avatars) {
  fitAvatarsCache = avatars;
  const sel = $("fit-avatar");
  sel.innerHTML = avatars.map((a) =>
    `<option value="${a.avatar_id}">${esc(sexWord(a.sex))}, ${a.height} cm — ${ageWord(a.age)}</option>`).join("")
    || '<option value="">no avatar yet — build one on the Base or Video tab</option>';
  $("fit-avatar-note").textContent = `${avatars.length} avatar(s)`;
  if (fitPreset) {
    if (avatars.some((a) => a.avatar_id === fitPreset)) sel.value = fitPreset;
    else $("fit-avatar-note").textContent += " — that avatar is not in the list";
    fitPreset = null;
  }
  renderEaseInputs();
  renderWalkTypeOptions();
  renderComboSelectors();
  syncWalkOptions();
}

const sexWord = (s) => (String(s || "").toLowerCase() === "male" ? "male" : "female");
const ageWord = (a) => `${Math.round(Number(a) || 0)} years`;

/* Only the garments made for the selected avatar (owner, 24 Dec): a garment whose sex
   is set must match the avatar's sex (empty = unisex), and the avatar's age must sit
   inside the garment's age range (0/0 = all ages). The "show every garment" tick
   brings the whole list back, so an empty filter can never block the flow. */
function outfitFitsAvatar(o, avatar) {
  if (!avatar) return true;
  const sex = String(o.sex || "").toLowerCase().trim();
  const asex = String(avatar.sex || "").toLowerCase().trim();
  if (sex && asex && sex !== asex) return false;
  const age = Number(avatar.age);
  const lo = Number(o.min_age) || 0, hi = Number(o.max_age) || 0;
  if (Number.isFinite(age) && (lo > 0 || hi > 0) && (age < lo || age > hi)) return false;
  return true;
}

function fitOutfitOptions(gallery) {
  const q = ($("fit-filter").value || "").toLowerCase();
  const avatar = fitAvatarsCache.find((a) => a.avatar_id === $("fit-avatar").value);
  const showAll = $("fit-outfit-all").checked;
  const matchText = (o) => !q || `${o.name} ${o.category} ${o.outfit_id}`.toLowerCase().includes(q);
  const rows = gallery.filter((o) => matchText(o) && (showAll || outfitFitsAvatar(o, avatar)));
  const keep = $("fit-outfit").value;
  $("fit-outfit").innerHTML = rows.map((o) =>
    `<option value="${o.outfit_id}">${esc(o.name)} (${esc(o.category)})${o.built ? "" : " — picture on first pick"}</option>`).join("")
    || (avatar && !showAll
        ? '<option value="">no garment is made for this avatar — tick "show every garment" below</option>'
        : '<option value="">no outfit matches — clear the filter or build the gallery</option>');
  if (rows.some((o) => o.outfit_id === keep)) $("fit-outfit").value = keep;
  if (avatar && !showAll) {
    $("fit-outfit-note").textContent =
      `${rows.length} of ${gallery.length} garments fit ${avatar.avatar_id} (${sexWord(avatar.sex)}, age ${Math.round(Number(avatar.age) || 0)}) — the rest are hidden as not made for this avatar`;
  } else if (avatar) {
    $("fit-outfit-note").textContent =
      `showing every garment (${rows.length} of ${gallery.length}) — some are not made for ${sexWord(avatar.sex)}, age ${Math.round(Number(avatar.age) || 0)}`;
  } else {
    $("fit-outfit-note").textContent = `${rows.length} of ${gallery.length} outfits`;
  }
  showFitOutfitPreview();
}

/* The garment's own preview, the moment it is picked: its picture when one exists;
   otherwise its real colours at once, and the picture is drawn in the background. */
function outfitSwatches(spec) {
  try {
    const s = typeof spec === "string" ? JSON.parse(spec) : spec;
    return (s.pieces || []).map((p) => {
      const colour = (p.look && p.look.colour) || "#8a93a3";
      const pattern = (p.look && p.look.pattern) || "solid";
      const label = `${p.name || p.kind} · ${p.fabric || ""} · ${pattern}`;
      return `<span class="swatch" style="background:${colour}" title="${esc(label)}"></span>${esc(label)}`;
    }).join("<br>");
  } catch { return ""; }
}

async function showFitOutfitPreview() {
  const token = ++fitPreviewToken;              // a newer pick wins over a slow answer
  const box = $("fit-outfit-preview");
  const id = $("fit-outfit").value;
  if (!id) { box.innerHTML = '<p class="hint">choose an outfit — its picture appears here</p>'; return; }
  let row = fitGalleryCache.find((o) => o.outfit_id === id);
  if (!row) { try { row = await api(`/api/gallery/${id}`); } catch (e) {
    box.innerHTML = `<p class="hint">cannot load this outfit: ${esc(e.message)}</p>`; return; } }
  const swatches = outfitSwatches(row.spec);
  const facts = `<b>${esc(row.name)}</b><br><small>${esc(row.category || "")} ${esc(row.sex || "")} ${esc(row.age_group || "")}</small>`;
  const paint = (inner) => { if (token === fitPreviewToken) box.innerHTML = inner; };
  if (row.built && row.thumbnail) {
    paint(`${facts}<br><img class="outfit-thumb" alt="${esc(row.name)}" src="/api/gallery/${row.outfit_id}/artifacts/${row.thumbnail}">`
      + (row.preview ? `<div class="row"><button class="link" id="fit-outfit-3d">Open 3D preview</button></div>` : "")
      + (swatches ? `<p class="hint">${swatches}</p>` : ""));
    if ($("fit-outfit-3d")) $("fit-outfit-3d").addEventListener("click", () =>
      popupGlb(`/api/gallery/${row.outfit_id}/artifacts/${row.preview}`, `${row.name} — 3D garment`,
        "the garment as built — drag to turn, pinch or scroll to zoom"));
    return;
  }
  paint(`${facts}<br>${swatches ? `<p class="hint">${swatches}</p>` : ""}`
    + '<p class="hint" id="fit-preview-note">no picture yet — drawing it now (a minute or two, saved for next time)…</p>');
  try {
    await api(`/api/gallery/${id}/preview`, { method: "POST" });
  } catch (e) {
    paint(`${facts}<br>${swatches ? `<p class="hint">${swatches}</p>` : ""}`
      + `<p class="hint">no picture yet — it could not be started: ${esc(e.message)}</p>`);
    return;
  }
  // poll until the picture is ready, the build fails, or the shopper picks another outfit
  for (let i = 0; i < 150 && token === fitPreviewToken; i++) {
    await new Promise((r) => setTimeout(r, 4000));
    if (token !== fitPreviewToken) return;
    try {
      const now = await api(`/api/gallery/${id}`);
      if (now.preview_state === "ready") {
        const cached = fitGalleryCache.find((o) => o.outfit_id === id);
        if (cached) Object.assign(cached, { built: 1, thumbnail: now.thumbnail, preview: now.preview });
        showFitOutfitPreview();
        return;
      }
      if (String(now.preview_state).startsWith("failed")) {
        paint(`${facts}<br>${swatches ? `<p class="hint">${swatches}</p>` : ""}`
          + `<p class="hint">the picture could not be drawn: ${esc(now.preview_state)}</p>`);
        return;
      }
    } catch { /* a missed poll just tries again */ }
  }
}

/* Custom ease (owner, 24 Dec): every body measurement of the chosen avatar, with its
   value, as an input. The cutter uses six of them; the rest stay greyed out. It is only
   shown and sent in Custom-Tailored mode. */
const EASE_PART = { chest: "chest", waist: "waist", hip: "hip", thigh: "thigh", upper_arm: "arm", calf: "calf" };
const MEASURE_LABEL = {
  height: "height", weight: "weight", neck: "neck", shoulder_width: "shoulder width", chest: "chest",
  underbust: "underbust", waist: "waist", hip: "hip", back_length: "back length", sleeve: "sleeve",
  upper_arm: "upper arm", wrist: "wrist", inseam: "inseam", outseam: "outseam", thigh: "thigh",
  knee: "knee", calf: "calf", ankle: "ankle",
};
const easeValues = {};   // measurement -> the typed value, kept across redraws

function renderEaseInputs() {
  const avatar = fitAvatarsCache.find((a) => a.avatar_id === $("fit-avatar").value);
  const box = $("fit-ease-list");
  const m = (avatar && avatar.measurements) || {};
  const keys = Object.keys(m).filter((k) => typeof m[k] === "number" && Number.isFinite(m[k]));
  if (!keys.length) { box.innerHTML = '<p class="hint">choose an avatar first — its measurements appear here</p>'; return; }
  box.innerHTML = keys.map((k) => {
    const used = Object.prototype.hasOwnProperty.call(EASE_PART, k);
    if (!(k in easeValues)) easeValues[k] = used ? "2" : "";
    return `<label class="ease-row${used ? "" : " off"}">
      <span>${MEASURE_LABEL[k] || k.replace(/_/g, " ")} <small>body ${m[k].toFixed(1)} cm</small></span>
      <input type="number" step="0.5" data-ease="${k}" value="${easeValues[k]}" ${used ? "" : "disabled"}>
      <small>${used ? "ease, cm" : "not used by the cut yet"}</small></label>`;
  }).join("");
  box.querySelectorAll("[data-ease]").forEach((inp) => inp.addEventListener("input", () => {
    easeValues[inp.dataset.ease] = inp.value;
  }));
}

function syncFitMode() {
  const custom = $("fit-mode").value === "custom_tailored";
  $("fit-ease").hidden = !custom;
  if (custom) renderEaseInputs();
}

/* Colour palette and fabric chart (owner, 24 Dec): the choice is applied to every piece
   of the garment each time it is fitted. Nothing chosen = the garment's own values. */
let paletteCatalogue = null;
const fitLook = { palette: "", fabric: "" };

async function loadLookCatalogue() {
  if (!paletteCatalogue) {
    try { paletteCatalogue = await api("/api/palette"); }
    catch (e) { $("fit-look-note").textContent = `cannot load the palette: ${e.message}`; return; }
  }
  renderLook();
}

function renderLook() {
  if (!paletteCatalogue) return;
  const { palette = [], fabrics = [] } = paletteCatalogue;
  $("fit-palette").innerHTML = `<button type="button" class="swatch-pick${fitLook.palette ? "" : " on"}" data-pal="">Garment's own</button>`
    + palette.map((c) => `<button type="button" class="swatch-pick${fitLook.palette === c.id ? " on" : ""}"
        data-pal="${c.id}" title="${esc(c.name)} ${esc(c.hex)}"><span class="swatch" style="background:${c.hex}"></span>${esc(c.name)}</button>`).join("");
  $("fit-fabric").innerHTML = '<option value="">Garment\'s own fabric</option>'
    + fabrics.map((f) => `<option value="${f.fabric}"${fitLook.fabric === f.fabric ? " selected" : ""}>${esc(f.name)} — ${esc(f.fibre)}</option>`).join("");
  $("fit-fabric-chart").innerHTML = `<table class="chart"><tr><th>Fabric</th><th>Fibre</th><th>Weight</th><th>Drape</th><th>Stretch</th><th>Care</th><th>Typical use</th></tr>`
    + fabrics.map((f) => `<tr class="${fitLook.fabric === f.fabric ? "on" : ""}"><td>${esc(f.name)}</td><td>${esc(f.fibre)}</td>
        <td>${f.weight_gsm} g/m²</td><td>${esc(f.drape)}</td><td>${esc(f.stretch)}</td><td>${esc(f.care)}</td><td>${esc(f.use)}</td></tr>`).join("")
    + "</table>";
  const colour = palette.find((c) => c.id === fitLook.palette);
  const fabric = fabrics.find((f) => f.fabric === fitLook.fabric);
  $("fit-look-note").textContent =
    `Fitting will use ${colour ? colour.name : "the garment's own colour"} and ${fabric ? fabric.name : "the garment's own fabric"}`;
}

$("fit-palette").addEventListener("click", (e) => {
  const b = e.target.closest("[data-pal]");
  if (!b) return;
  fitLook.palette = b.dataset.pal;
  renderLook();
});
$("fit-fabric").addEventListener("change", () => { fitLook.fabric = $("fit-fabric").value; renderLook(); });

/* ------------------------------------------------------- outfit combination */
/* Any inner or outer top and bottom, chosen from the garments made for this avatar.
   The pieces are merged into one spec and fitted together (owner, 24 Dec). */
const COMBO_ROLES = [
  { key: "inner-top", label: "Inner top", select: "combo-inner-top", kinds: ["top"], layer: (l) => l <= 2 },
  { key: "outer-top", label: "Outer top", select: "combo-outer-top", kinds: ["top"], layer: (l) => l >= 2 },
  { key: "inner-bottom", label: "Inner bottom", select: "combo-inner-bottom", kinds: ["trousers", "skirt"], layer: (l) => l <= 2 },
  { key: "outer-bottom", label: "Outer bottom", select: "combo-outer-bottom", kinds: ["trousers", "skirt"], layer: (l) => l >= 3 },
];
let fitCombo = {};   // role key -> {outfit_id, name, pieces}

function rowSpec(row) {
  try { return typeof row.spec === "string" ? JSON.parse(row.spec) : row.spec; } catch { return null; }
}

function comboRolePieces(row, role) {
  const spec = rowSpec(row);
  if (!spec || !Array.isArray(spec.pieces)) return [];
  return spec.pieces.filter((p) => role.kinds.includes(p.kind) && role.layer(Number(p.layer) || 1));
}

function renderComboSelectors() {
  const avatar = fitAvatarsCache.find((a) => a.avatar_id === $("fit-avatar").value);
  COMBO_ROLES.forEach((role) => {
    const sel = $(role.select);
    if (!sel) return;
    const options = fitGalleryCache.filter((o) => outfitFitsAvatar(o, avatar)
      && comboRolePieces(o, role).length);
    const keep = fitCombo[role.key] ? fitCombo[role.key].outfit_id : "";
    sel.innerHTML = '<option value="">None</option>'
      + options.map((o) => `<option value="${o.outfit_id}">${esc(o.name)} (${esc(o.category)})</option>`).join("");
    if (keep && options.some((o) => o.outfit_id === keep)) sel.value = keep;
    else if (keep) delete fitCombo[role.key];
  });
  renderComboList();
}

function renderComboList() {
  const box = $("fit-combo-list");
  const items = COMBO_ROLES
    .filter((r) => fitCombo[r.key])
    .map((r) => {
      const c = fitCombo[r.key];
      const names = c.pieces.map((p) => esc(p.name || p.kind)).join(", ");
      return `<div class="combo-item">
        <span class="badge">${esc(r.label)}</span> ${esc(c.name)} — ${names}
        <button type="button" class="link danger" data-combo-del="${r.key}">remove</button>
      </div>`;
    }).join("");
  const count = comboPieces().length;
  box.innerHTML = items || '<p class="hint">nothing added yet — choose a garment above</p>';
  $("fit-combo-note").textContent = count
    ? `${count} piece${count === 1 ? "" : "s"} in this combination`
    : "";
}

function comboPieces() {
  const seen = new Set();
  const out = [];
  COMBO_ROLES.forEach((r) => {
    (fitCombo[r.key]?.pieces || []).forEach((p) => {
      const key = `${p.kind}|${p.name}|${p.layer}|${p.fabric}`;
      if (seen.has(key)) return;
      seen.add(key);
      out.push(p);
    });
  });
  return out;
}

function comboSpec() {
  const pieces = comboPieces();
  return { name: "My combination", pieces };
}

COMBO_ROLES.forEach((role) => {
  $(role.select).addEventListener("change", () => {
    const value = $(role.select).value;
    if (!value) delete fitCombo[role.key];
    else {
      const row = fitGalleryCache.find((o) => o.outfit_id === value);
      if (row) fitCombo[role.key] = { outfit_id: row.outfit_id, name: row.name, pieces: comboRolePieces(row, role) };
    }
    renderComboList();
  });
});
$("combo-clear").addEventListener("click", () => { fitCombo = {}; renderComboSelectors(); });

/* the catalogue / builder switch */
$("fit-source").addEventListener("click", (e) => {
  const b = e.target.closest("[data-source]");
  if (!b) return;
  document.querySelectorAll("#fit-source button").forEach((x) => x.classList.toggle("active", x === b));
  const builder = b.dataset.source === "builder";
  $("fit-source-catalogue").hidden = builder;
  $("fit-source-builder").hidden = !builder;
});

/* ------------------------------------------------------------- walk options */
/* Ramp walk assets in the Fit screen. The reusable-type list is filtered by the
   avatar's sex and age, and the default choice generates a new walk for this avatar
   instead of replaying a cached one (owner, 24 Dec). */
let fitStagesCache = [];
let fitWalksCache = [];

function avatarWalkMatch(w, avatar) {
  if (!avatar) return true;
  const sex = String(avatar.sex || "").toLowerCase().trim();
  const age = Number(avatar.age);
  const wsex = String(w.sex || "").toLowerCase().trim();
  if (wsex && sex && wsex !== sex) return false;
  const lo = Number(w.min_age) || 0, hi = Number(w.max_age) || 0;
  if (Number.isFinite(age) && (lo > 0 || hi > 0) && (age < lo || age > hi)) return false;
  return true;
}

function newWalkTypeId() {
  const avatar = fitAvatarsCache.find((a) => a.avatar_id === $("fit-avatar").value);
  if (!avatar) return "";
  const match = fitWalksCache.find((w) => !w.reference && avatarWalkMatch(w, avatar));
  return match ? match.type_id : "";
}

function renderWalkTypeOptions() {
  const sel = $("fit-walk-type");
  const avatar = fitAvatarsCache.find((a) => a.avatar_id === $("fit-avatar").value);
  const matches = fitWalksCache.filter((w) => avatarWalkMatch(w, avatar));
  const cached = matches.filter((w) => w.built);
  sel.innerHTML = `<option value="${WALK_FRESH}">Generate a new walk for this avatar (not cached)</option>`
    + cached.map((w) => `<option value="${w.type_id}">${esc(w.name || w.type_id)} — cached, reused</option>`).join("");
  if (!sel.value) sel.value = WALK_FRESH;
  $("fit-walk-type-note").textContent = avatar
    ? `${matches.length} walk type${matches.length === 1 ? "" : "s"} match ${sexWord(avatar.sex)}, age ${Math.round(Number(avatar.age) || 0)} — ${cached.length} already cached`
    : "choose an avatar to see the walk types made for it";
}

function suggestWalkType() {
  const sel = $("fit-walk-type");
  sel.value = WALK_FRESH;                     // the default is always a fresh walk
  const avatar = fitAvatarsCache.find((a) => a.avatar_id === $("fit-avatar").value);
  if (!avatar) { $("fit-walk-type-note").textContent = "choose an avatar first"; return; }
  const fresh = newWalkTypeId();
  const label = fitWalksCache.find((w) => w.type_id === fresh);
  $("fit-walk-type-note").textContent = fresh
    ? `a new ${(label && label.name) || fresh} walk will be generated for this avatar — not a cached one`
    : "no walk category matches this avatar yet — the job will pick one";
}

async function loadWalkAssetsIntoFit() {
  try {
    fitStagesCache = await api("/api/stages");
    $("fit-stage").innerHTML = fitStagesCache.map((st) =>
      `<option value="${st.stage_id}">${esc(st.name)}${st.default ? " — default, cached" : ""}</option>`).join("");
    $("fit-stage-note").textContent = fitStagesCache.length
      ? `${fitStagesCache.length} stage(s) cached — a selected stage is reused, not rebuilt`
      : "no stages — the default ramp is used";
  } catch (e) {
    $("fit-stage").innerHTML = '<option value="white_cyclorama">Minimalist White Cyclorama Stage</option>';
    $("fit-stage-note").textContent = `cannot load stages: ${e.message}`;
  }
  try {
    fitWalksCache = await api("/api/walks");
    renderWalkTypeOptions();
    suggestWalkType();
  } catch (e) {
    fitWalksCache = [];
    $("fit-walk-type").innerHTML = `<option value="${WALK_FRESH}">Generate a new walk</option>`;
    $("fit-walk-type-note").textContent = `cannot load walk types: ${e.message}`;
  }
}

/* the whole ramp-walk block belongs to the tick: nothing is shown or sent without it */
function syncWalkOptions() {
  const walk = $("fit-walk").checked;
  $("fit-walk-options").hidden = !walk;
}

async function refreshFitSelectors() {
  $("fit-avatar-note").textContent = "loading…";
  $("fit-outfit-note").textContent = "loading…";
  api("/api/avatars").then(fitAvatarOptions).catch((e) => {
    $("fit-avatar").innerHTML = '<option value="">cannot load avatars</option>';
    $("fit-avatar-note").textContent = `cannot load avatars: ${e.message}`;
  });
  api("/api/gallery").then((list) => {
    fitGalleryCache = list;
    fitOutfitOptions(list);
    renderComboSelectors();
  }).catch((e) => {
    $("fit-outfit").innerHTML = '<option value="">cannot load outfits</option>';
    $("fit-outfit-note").textContent = `cannot load outfits: ${e.message}`;
  });
  loadWalkAssetsIntoFit();
  loadLookCatalogue();
  syncFitMode();
  syncWalkOptions();
}

$("fit-filter").addEventListener("input", () => fitOutfitOptions(fitGalleryCache));
$("fit-outfit").addEventListener("change", () => showFitOutfitPreview());
$("fit-avatar").addEventListener("change", () => {
  suggestWalkType();
  renderWalkTypeOptions();
  renderEaseInputs();
  fitOutfitOptions(fitGalleryCache);   // a new avatar means a new valid-garment list
  renderComboSelectors();
});
$("fit-outfit-all").addEventListener("change", () => fitOutfitOptions(fitGalleryCache));
$("fit-mode").addEventListener("change", syncFitMode);
$("fit-walk").addEventListener("change", syncWalkOptions);

function builderMode() {
  const active = document.querySelector("#fit-source button.active");
  return !!active && active.dataset.source === "builder";
}

/* every option back to its default, so the next fitting starts clean (owner, 24 Dec) */
function resetFitForm() {
  $("fit-filter").value = "";
  $("fit-outfit").value = "";
  showFitOutfitPreview();
  fitLook.palette = "";
  fitLook.fabric = "";
  renderLook();
  $("fit-mode").value = "auto_size_tier";
  syncFitMode();
  for (const k of Object.keys(easeValues)) delete easeValues[k];
  renderEaseInputs();
  $("fit-walk").checked = false;
  $("fit-seconds").value = "15";
  syncWalkOptions();
  const stage = $("fit-stage");
  if (stage.options.length) {
    const def = [...stage.options].find((o) => o.text.includes("default"))
      || [...stage.options].find((o) => o.value === "white_cyclorama");
    stage.value = def ? def.value : stage.options[0].value;
  }
  renderWalkTypeOptions();
  suggestWalkType();
  fitCombo = {};
  renderComboSelectors();
  document.querySelectorAll("#fit-source button").forEach((x) =>
    x.classList.toggle("active", x.dataset.source === "catalogue"));
  $("fit-source-catalogue").hidden = false;
  $("fit-source-builder").hidden = true;
  $("fit-result").textContent = "";
}

$("fit-start").addEventListener("click", async () => {
  const avatarId = $("fit-avatar").value;
  if (!avatarId) {
    say("fit-result", "pick an avatar first");
    return raiseAlert("pick an avatar first");
  }
  const building = builderMode();
  const outfitId = $("fit-outfit").value;
  if (!building && !outfitId) {
    say("fit-result", "pick an outfit");
    return raiseAlert("pick an avatar and an outfit first");
  }
  if (building && !comboPieces().length) {
    say("fit-result", "add at least one garment to the combination");
    return raiseAlert("add at least one garment to the combination first");
  }
  try {
    say("fit-result", "starting…");
    const [avatars, gallery] = await Promise.all([api("/api/avatars"), api("/api/gallery")]);
    const avatar = avatars.find((a) => a.avatar_id === avatarId);
    const walk = $("fit-walk").checked;
    const req = {
      workflow: "C", avatar: avatar.folder, mode: $("fit-mode").value, video: walk,
    };
    if (walk) {
      req.seconds = Number($("fit-seconds").value);
      req.stage_id = $("fit-stage").value || "white_cyclorama";
      const wt = $("fit-walk-type").value;
      if (wt === WALK_FRESH) {
        const fresh = newWalkTypeId();
        if (fresh) req.walk_type = fresh;
        req.walk_fresh = true;
      } else if (wt) {
        req.walk_type = wt;
      }
    }
    if (building) {
      const spec = comboSpec();
      req.spec = spec;
      req.name = spec.name;
    } else {
      const outfit = gallery.find((o) => o.outfit_id === outfitId);
      // The API may hand `spec` back already parsed — never assume a string.
      const spec = typeof outfit.spec === "string" ? JSON.parse(outfit.spec) : outfit.spec;
      if (spec) req.spec = spec;
      req.outfit = outfit.outfit_id;   // the agent fits by catalogue id when it exists
      req.variant = outfit.variant || ""; // there, and falls back to the spec otherwise
      req.name = outfit.name;
    }
    if ($("fit-mode").value === "custom_tailored") {
      const ease = {};
      document.querySelectorAll("[data-ease]:not([disabled])").forEach((inp) => {
        const part = EASE_PART[inp.dataset.ease];
        if (part && inp.value !== "") ease[part] = Number(inp.value);
      });
      req.ease = ease;
    }
    const look = {};
    if (fitLook.palette) look.palette_id = fitLook.palette;
    if (fitLook.fabric) look.fabric = fitLook.fabric;
    if (Object.keys(look).length) req.look = look;
    const run = await api("/api/agent/run", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
    });
    follow(run.job_id, "fit-result", "the fitting");
    // a successful request resets the form and hands the screen to Jobs (owner, 24 Dec)
    resetFitForm();
    document.querySelector('[data-screen="jobs"]').click();
  } catch (e) {
    say("fit-result", `could not start: ${e.message}`);
    raiseAlert(`the fitting could not be started: ${e.message}`);
  }
});

/* ---------------------------------------------------------------- jobs */
/* Live progress: agent pipelines run three stages; the bar advances as each stage
   starts (the SSE stream replays history, so a reload catches up). */
const STAGE_LABEL = {
  sample_video: "sampling your capture",
  video_measure: "measuring your body",
  photo_to_asset: "reading the outfit photos",
  multi_sample_fuse: "building the 3D garment",
  fit_outfit: "fitting to your avatar",
  walk_bake: "baking the cloth simulation",
  walk_render: "rendering the walk video",
  job: "finalising outputs",
};
const AGENT_STAGES = 3;
const TERMINAL = ["DONE", "NEEDS_REVIEW", "REFUSED", "BROKE", "CANCELLED"];
const jobState = {};   // job_id -> {started:Set, status, label}
const watchers = {};   // job_id -> EventSource
let lastJobs = [];
let jobsView = "cards";

const JOB_GROUPS = [
  { key: "active", title: "Running & queued", statuses: ["RUNNING", "QUEUED"], cls: "run" },
  { key: "review", title: "Needs review", statuses: ["NEEDS_REVIEW"], cls: "review" },
  { key: "done", title: "Completed", statuses: ["DONE"], cls: "ok" },
  { key: "failed", title: "Broke", statuses: ["BROKE", "REFUSED"], cls: "fail" },
  { key: "cancelled", title: "Cancelled", statuses: ["CANCELLED"], cls: "skip" },
];

function progressOf(j) {
  const st = jobState[j.job_id];
  const status = TERMINAL.includes(j.status) ? j.status : (st && st.status) || j.status;
  if (status === "DONE") return [100, "done", ""];
  if (status === "NEEDS_REVIEW") return [100, "needs review", ""];
  if (status === "CANCELLED")
    return [st && st.started.size ? Math.max(12, (st.started.size / AGENT_STAGES) * 90) : 100,
            "stopped", "stop"];
  if (status === "REFUSED" || status === "BROKE")
    return [st && st.started.size ? Math.max(12, (st.started.size / AGENT_STAGES) * 90) : 100,
            (st && st.label) || status.toLowerCase(), "fail"];
  if (st && st.started.size)
    return [Math.min(92, 6 + (st.started.size / AGENT_STAGES) * 86), st.label || "running", ""];
  return status === "RUNNING" ? [50, "running", ""] : [4, "queued", ""];
}

function jobCard(j, cls) {
  const fmtTime = (ts) => new Date(ts * 1000)
    .toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const fmtDur = (s) => s >= 3600 ? `${Math.floor(s / 3600)}h ${Math.round(s % 3600 / 60)}m`
    : s >= 60 ? `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`
    : `${Math.max(0, Math.round(s))}s`;
  const [pct, label] = progressOf(j);
  const active = !TERMINAL.includes(j.status);
  const st = jobState[j.job_id];
  const started = j.started_at || j.created_at;
  const dur = (j.finished_at || Date.now() / 1000) - started;
  const when = started
    ? `started ${fmtTime(started)} · ${active ? "running " : "took "}${fmtDur(dur)}`
    : "";
  return `<li class="card job-card st-${cls}" data-job="${j.job_id}">
    <div class="job-card-head">
      <b>${esc(j.template)}</b> <span class="pill ${cls}">${esc(j.status)}</span>
      <span class="pct">${Math.round(pct)}%</span>
    </div>
    <div class="bar ${cls}"><div class="fill" style="width:${pct}%"></div></div>
    <small class="stage">${esc(label)}${st && st.live ? ` — ${esc(st.live)}` : ""}</small>
    <small>${esc(j.job_id)}</small><br><small class="stage">${esc(when)}</small>
    <div class="row">
      <button class="link" data-log>Log</button>
      ${active ? '<button class="link" data-cancel>Cancel</button>' : ""}
      <button class="link danger" data-del>Delete</button>
    </div></li>`;
}

function jobCompactRow(j, cls) {
  const [pct, label] = progressOf(j);
  const active = !TERMINAL.includes(j.status);
  return `<li class="job-compact-row st-${cls}" data-job="${j.job_id}">
    <span class="pill ${cls}">${esc(j.status)}</span>
    <b>${esc(j.template)}</b>
    <span class="stage">${esc(label)}</span>
    <span class="pct">${Math.round(pct)}%</span>
    <button class="link" data-log>Log</button>
    ${active ? '<button class="link" data-cancel>Cancel</button>' : ""}
    <button class="link danger" data-del>Delete</button>
  </li>`;
}

function renderJobList(jobs) {
  const counts = JOB_GROUPS.map((g) =>
    [g, jobs.filter((j) => g.statuses.includes(j.status))] ).filter(([, l]) => l.length);
  const running = jobs.filter((j) => ["RUNNING", "QUEUED"].includes(j.status)).length;
  const done = jobs.filter((j) => j.status === "DONE").length;
  const broke = jobs.filter((j) => ["BROKE", "REFUSED"].includes(j.status)).length;
  $("jobs-count").textContent = jobs.length
    ? `${jobs.length} job${jobs.length === 1 ? "" : "s"} · ${running} running · ${done} completed · ${broke} broke`
    : "";
  const html = counts.map(([g, list]) => {
    const body = jobsView === "cards"
      ? `<ul class="cards job-cards">${list.map((j) => jobCard(j, g.cls)).join("")}</ul>`
      : `<ul class="job-compact">${list.map((j) => jobCompactRow(j, g.cls)).join("")}</ul>`;
    return `<section class="job-group st-${g.cls}">
      <h3 class="job-group-title">${esc(g.title)} <span class="badge">${list.length}</span></h3>
      ${body}</section>`;
  }).join("");
  $("job-list").innerHTML = html || '<p class="hint">no jobs yet — start one on Base, Video, Outfit or Fit</p>';
}

function ingest(jobId, ev) {
  const st = jobState[jobId] || (jobState[jobId] = { started: new Set(), status: "QUEUED", label: "", live: "" });
  st.status = ev.status;
  const m = /stage (\S+) attempt (\d+)/.exec(ev.detail || "");
  if (m) {
    st.started.add(m[1]);
    st.label = (STAGE_LABEL[m[1]] || m[1]) + (Number(m[2]) > 1 ? ` — attempt ${m[2]}` : "");
    st.live = "";
  }
  if (ev.status === "PROGRESS" && ev.detail) st.live = ev.detail;   // heartbeats, frame counts
  if (!logLines[jobId]) logLines[jobId] = [];
  logLines[jobId].push({ status: ev.status, detail: ev.detail || "", at: ev.at });
  if (logView.jobId === jobId && !$("log-modal").classList.contains("hidden")) {
    const box = $("log-lines");
    const stick = box.scrollHeight - box.scrollTop - box.clientHeight < 24;
    logView.shown += 1;
    renderLog(stick);
  }
  if ($("screen-jobs").classList.contains("active")) renderJobList(lastJobs);
}

/* ---------------------------------------------------------------- log window */
/* The log is the job's event story: stage starts, results, repairs, the end.
   It opens on the latest 10 lines; scrolling to the top loads 10 more each time. */
const logLines = {};   // job_id -> [{status, detail, at}]
const logView = { jobId: null, shown: 10 };
const fmtLog = (e) => `${e.at ?? ""}  ${e.status}  ${e.detail || ""}`;

function renderLog(stick = false) {
  const lines = logLines[logView.jobId] || [];
  const box = $("log-lines");
  const visible = lines.slice(Math.max(0, lines.length - logView.shown));
  box.innerHTML = visible.map((e) => `<div class="log-line">${esc(fmtLog(e))}</div>`).join("")
    || '<div class="log-line">no log yet</div>';
  if (stick) box.scrollTop = box.scrollHeight;
}

async function openLog(jobId) {
  if (!logLines[jobId] || !logLines[jobId].length) {
    const j = await api(`/api/jobs/${jobId}`);
    logLines[jobId] = j.events || [];
  }
  logView.jobId = jobId;
  logView.shown = 10;
  $("log-title").textContent = jobId;
  $("log-modal").classList.remove("hidden");
  renderLog(true);
}

$("log-lines").addEventListener("scroll", () => {
  const box = $("log-lines");
  if (box.scrollTop > 0) return;
  const lines = logLines[logView.jobId] || [];
  if (logView.shown >= lines.length) return;
  logView.shown += 10;
  const before = box.scrollHeight;
  renderLog(false);
  box.scrollTop = box.scrollHeight - before; // keep the reader's place
});

function copyText(text) {
  const fallback = () => {
    const ta = document.createElement("textarea");
    ta.value = text;
    document.body.appendChild(ta);
    ta.select();
    try { document.execCommand("copy"); } catch { /* clipboard unavailable */ }
    ta.remove();
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(text).catch(fallback);
  } else fallback();
}

$("log-copy").addEventListener("click", () => {
  const lines = logLines[logView.jobId] || [];
  copyText(lines.map(fmtLog).join("\n"));
  $("log-copy").textContent = "copied";
  setTimeout(() => { $("log-copy").textContent = "Copy"; }, 1200);
});
$("log-close").addEventListener("click", () => {
  $("log-modal").classList.add("hidden");
  logView.jobId = null;
});

/* the jobs view switch */
$("jobs-view").addEventListener("click", (e) => {
  const b = e.target.closest("[data-jobs-view]");
  if (!b) return;
  jobsView = b.dataset.jobsView;
  document.querySelectorAll("#jobs-view button").forEach((x) => x.classList.toggle("active", x === b));
  renderJobList(lastJobs);
});

/* one delegated listener — the list re-renders every poll */
$("job-list").addEventListener("click", async (e) => {
  const li = e.target.closest("[data-job]");
  if (!li) return;
  const id = li.dataset.job;
  const btn = e.target.closest("button");
  if (btn && btn.dataset.log !== undefined) return openLog(id);
  if (btn && btn.dataset.cancel !== undefined) {
    btn.disabled = true;
    try { await api(`/api/jobs/${id}/cancel`, { method: "POST" }); }
    catch (err) { alert(err.message); }
    return refreshJobs();
  }
  if (btn && btn.dataset.del !== undefined) {
    if (!await confirmDanger(`Delete ${id} and all its files?`, { title: "Delete this job?" })) return;
    try { await api(`/api/jobs/${id}`, { method: "DELETE" }); }
    catch (err) { alert(err.message); }
    return refreshJobs();
  }
  showJob(id);
});

function watchJob(j) {
  if (watchers[j.job_id] || TERMINAL.includes(j.status)) return;
  const es = new EventSource(`/api/jobs/${j.job_id}/events`);
  watchers[j.job_id] = es;
  es.onmessage = (e) => {
    const ev = JSON.parse(e.data);
    ingest(j.job_id, ev);
    if (TERMINAL.includes(ev.status)) { es.close(); delete watchers[j.job_id]; }
  };
  es.onerror = () => { es.close(); delete watchers[j.job_id]; }; // the poll re-opens it
}

async function refreshJobs() {
  try {
    const jobs = await api("/api/jobs");
    lastJobs = jobs;
    jobs.forEach((j) => {
      if (!jobState[j.job_id]) jobState[j.job_id] = { started: new Set(), status: j.status, label: "" };
      watchJob(j);
    });
    renderJobList(jobs);
    refreshSelectedJob();
  } catch (e) { $("job-list").innerHTML = `<p class="hint">${esc(e.message)}</p>`; }
}
setInterval(() => { if ($("screen-jobs").classList.contains("active")) refreshJobs(); }, 5000);

/* The enterprise pipeline log (owner, 24 Dec): the five steps — avatar, outfit, fit,
   walk bake, walk render — each with its status, its processing time, every sub-step
   tagged created or used-cached, and every error. Built by the server from the
   agent's own records (GET /api/jobs/<id>/log); refreshes itself while the job runs.
   The panel is minimized by default (owner, 24 Dec). */
let selectedJobId = null;
let lastLogHtml = "";
const STEP_PILL = {
  done: ["done", "ok"], cached: ["from cache", "cached"], running: ["running…", "run"],
  failed: ["failed", "fail"], review: ["needs review", "review"], skipped: ["skipped", "skip"],
  pending: ["waiting", "pending"],
};
const fmtSecs = (s) => s == null ? ""
  : s >= 3600 ? `${Math.floor(s / 3600)}h ${Math.round(s % 3600 / 60)}m`
  : s >= 60 ? `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`
  : `${Number.isInteger(Number(s)) ? Number(s) : Number(s).toFixed(1)}s`;

/* the panel's plain-text copy (owner, 24 Dec): pipeline steps and the raw event stream,
   ready to paste into a message for deep debugging */
const copyBuf = {};   // job_id -> plain text of the last pipeline log drawn

function logAsText(jobId, log, j) {
  const out = [`Pipeline log — ${jobId}`, `status: ${log.status}`,
    log.workflow ? `workflow ${log.workflow}` : `template ${log.template || "job"}`];
  if (log.seconds != null) out.push(`total ${fmtSecs(log.seconds)}`);
  (log.steps || []).forEach((s) => {
    out.push("", `${s.n}. ${s.title} — ${s.status}${s.seconds != null ? ` — ${fmtSecs(s.seconds)}` : ""}`);
    if (s.detail) out.push(`   ${s.detail}`);
    (s.items || []).forEach((it) => out.push(`   - ${it.source === "cached" ? "used cached" : "created"}: ${it.label}${it.seconds != null ? ` (${fmtSecs(it.seconds)})` : ""}`));
    (s.errors || []).forEach((er) => out.push(`   ERROR: ${er}`));
  });
  (log.errors || []).forEach((er) => out.push(`ERROR: ${er}`));
  out.push("", "Raw event stream");
  (j.events || []).forEach((e) => out.push(`${e.at ?? ""}  ${e.status}  ${e.detail || ""}`));
  return out.join("\n");
}

async function jobLogHtml(jobId) {
  const [log, j] = await Promise.all([api(`/api/jobs/${jobId}/log`), api(`/api/jobs/${jobId}`)]);
  const steps = (log.steps || []).map((s) => {
    const [txt, cls] = STEP_PILL[s.status] || [s.status, "skip"];
    const items = (s.items || []).map((it) =>
      `<li class="jlog-item">
         <span class="src-tag ${it.source === "cached" ? "src-cached" : "src-created"}">${it.source === "cached" ? "used cached" : "created"}</span>
         <span class="jlog-item-label">${esc(it.label)}</span>
         <span class="jlog-time">${fmtSecs(it.seconds)}</span></li>`).join("");
    const errs = (s.errors || []).map((er) =>
      `<div class="jlog-error">${esc(er)}</div>`).join("");
    return `<div class="jlog-step st-${cls}">
      <div class="jlog-rail"><span class="jlog-dot"></span></div>
      <div class="jlog-body">
        <div class="jlog-head">
          <span class="jlog-n">${s.n}</span><b>${esc(s.title)}</b>
          <span class="pill ${cls}">${txt}</span>
          <span class="jlog-time">${fmtSecs(s.seconds)}</span>
        </div>
        <div class="jlog-detail">${esc(s.detail || "")}</div>
        ${items ? `<ul class="jlog-items">${items}</ul>` : ""}
        ${errs ? `<div class="jlog-errors">${errs}</div>` : ""}
      </div>
    </div>`;
  }).join("");
  const jobErrs = (log.errors || []).map((er) =>
    `<div class="jlog-error">${esc(er)}</div>`).join("");
  const files = (j.artifacts || []).map((f) =>
    `<a class="jlog-file" href="/api/jobs/${jobId}/artifacts/${f}" download>${esc(f)}</a>`).join("");
  const raw = (j.events || []).map((e) =>
    `<div class="log-line">${esc(`${e.at ?? ""}  ${e.status}  ${e.detail || ""}`)}</div>`).join("");
  copyBuf[jobId] = logAsText(jobId, log, j);
  return `<div class="jlog">
    <div class="jlog-top">
      <h3>Pipeline log — ${esc(jobId)}</h3>
      <button class="link jlog-copy" data-copy-log="${esc(jobId)}">Copy log</button>
      <div class="jlog-meta">
        <span class="pill ${log.status === "DONE" ? "ok" : TERMINAL.includes(log.status) && log.status !== "NEEDS_REVIEW" && log.status !== "CANCELLED" ? "fail" : log.status === "RUNNING" ? "run" : "pending"}">${esc(log.status)}</span>
        ${log.workflow ? `<span class="jlog-chip">workflow ${esc(log.workflow)}</span>` : `<span class="jlog-chip">${esc(log.template || "job")}</span>`}
        ${log.seconds != null ? `<span class="jlog-chip">total ${fmtSecs(log.seconds)}</span>` : ""}
      </div>
    </div>
    ${steps}
    ${jobErrs ? `<div class="jlog-errors jlog-errors-job"><b>Errors in this run</b>${jobErrs}</div>` : ""}
    ${files ? `<div class="jlog-files"><b>Files made by this run</b><div class="jlog-file-row">${files}</div></div>` : ""}
    <details class="spec jlog-raw"><summary>raw event stream (for deep debugging)</summary>
      <div class="log-lines">${raw || '<div class="log-line">no events</div>'}</div></details>
  </div>`;
}

/* one delegated listener for the panel's Copy button */
$("job-detail").addEventListener("click", (e) => {
  const b = e.target.closest("[data-copy-log]");
  if (!b) return;
  const id = b.dataset.copyLog;
  copyText(copyBuf[id] || "");
  b.textContent = "copied";
  setTimeout(() => { b.textContent = "Copy log"; }, 1200);
});

async function showJob(jobId) {
  selectedJobId = jobId;
  lastLogHtml = "";
  $("job-log-details").open = false;         // minimized by default
  $("job-log-details").querySelector("summary").textContent = `Pipeline log · ${jobId}`;
  try {
    const html = await jobLogHtml(jobId);
    lastLogHtml = html;
    $("job-detail").innerHTML = html;
  } catch (e) {
    $("job-detail").innerHTML = `<p class="hint">could not read the pipeline log: ${esc(e.message)}</p>`;
  }
}

async function refreshSelectedJob() {
  if (!selectedJobId) return;
  try {
    const html = await jobLogHtml(selectedJobId);
    if (html !== lastLogHtml) {   // only redraw when something actually changed
      lastLogHtml = html;
      $("job-detail").innerHTML = html;
    }
  } catch { /* keep the last log on screen */ }
}

/* ------------------------------------------------------------ popup windows */
/* Every 3D view, video, pattern and comparison opens in this popup (owner, 24 Dec):
   the Fit tab, the Outputs tab and the Assets tab each show their own things in it.
   A fresh viewer is made for each open, so no earlier model can linger in it. */
const MODEL_VIEWER_NOTE = "the interactive 3D preview needs the model-viewer script " +
  "(first load with internet). The Download link works regardless.";

function openPopup(title, dl) {
  $("popup-title").textContent = title;
  const body = $("popup-body");
  body.innerHTML = "";
  const link = $("popup-dl");
  link.hidden = !dl;
  if (dl) { link.href = dl; link.textContent = `Download ${dl.split("/").pop()}`; }
  $("popup").classList.remove("hidden");
  return body;
}

function closePopup() {
  $("popup").classList.add("hidden");
  $("popup-body").innerHTML = "";
}
$("popup-close").addEventListener("click", closePopup);
$("popup").addEventListener("click", (e) => { if (e.target === $("popup")) closePopup(); });
document.addEventListener("keydown", (e) => { if (e.key === "Escape") closePopup(); });

/* a 3D file in the popup; `note` says what the viewer is for */
function popupGlb(url, title, note) {
  const body = openPopup(title, url);
  if (!customElements.get("model-viewer")) {
    body.innerHTML = `<p class="hint">${MODEL_VIEWER_NOTE}</p>`;
    return;
  }
  body.innerHTML = `<model-viewer src="${url}" camera-controls touch-action="pan-y"
      alt="3D preview" style="width:100%;height:62vh"></model-viewer>
    <p class="hint">${note || "drag to turn, pinch or scroll to zoom"}</p>`;
  body.querySelector("model-viewer").addEventListener("error", () => {
    body.insertAdjacentHTML("beforeend", '<p class="hint">this 3D file could not be loaded — it is missing or damaged</p>');
  }, { once: true });
}

/* a video in the popup (the ramp-walk video, Output 3) */
function popupVideo(url, title) {
  const body = openPopup(title, url);
  body.innerHTML = `<video src="${url}" controls playsinline style="width:100%;border-radius:14px"></video>`;
}

/* 2–4 3D outputs side by side (owner, 24 Dec) */
function popupCompare(items) {
  const body = openPopup(`${items.length} models — compare`, null);
  if (!customElements.get("model-viewer")) {
    body.innerHTML = `<p class="hint">${MODEL_VIEWER_NOTE}</p>`;
    return;
  }
  body.innerHTML = `<div class="compare-grid">` + items.map((it) => `
    <div class="compare-cell">
      <b>${esc(it.title)}</b>
      <model-viewer src="${it.url}" camera-controls touch-action="pan-y" alt="${esc(it.title)}"
        style="width:100%;height:46vh"></model-viewer>
    </div>`).join("") + `</div>
    <p class="hint">each model turns on its own — drag to turn, pinch or scroll to zoom</p>`;
}

/* --------------------------------------------------------- danger confirm */
/* Every delete asks in a popup with a danger sign first (owner, 24 Dec). */
let confirmResolver = null;

function confirmDanger(message, { title = "Are you sure?", ok = "Delete" } = {}) {
  return new Promise((resolve) => {
    $("confirm-title").textContent = title;
    $("confirm-message").textContent = message;
    $("confirm-ok").textContent = ok;
    $("confirm-modal").classList.remove("hidden");
    confirmResolver = resolve;
  });
}
function settleConfirm(yes) {
  $("confirm-modal").classList.add("hidden");
  const r = confirmResolver;
  confirmResolver = null;
  if (r) r(yes);
}
$("confirm-ok").addEventListener("click", () => settleConfirm(true));
$("confirm-cancel").addEventListener("click", () => settleConfirm(false));
$("confirm-modal").addEventListener("click", (e) => {
  if (e.target === $("confirm-modal")) settleConfirm(false);
});
document.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && !$("confirm-modal").classList.contains("hidden")) settleConfirm(false);
});

/* ---------------------------------------------------------------- outputs */
/* A plain avatar thumbnail (owner, 24 Dec), distinct by sex and age: the body's own
   picture when one exists, otherwise a drawn figure in the avatar's proportions —
   a child is drawn with a larger head, a man with broader shoulders, a woman with
   wider hips, and each group keeps its own colours. */
function avatarThumb(a) {
  const img = (a.artifacts || []).find((f) => /\.(jpe?g|png|webp)$/i.test(f));
  if (img) return `<img class="avatar-photo" alt="your avatar" src="/api/avatars/${a.avatar_id}/artifacts/${img}">`;
  const m = a.measurements || {};
  const h = Number(a.height) || 170;
  const age = Number(a.age) || 30;
  const male = sexWord(a.sex) === "male";
  const child = age < 13, teen = age >= 13 && age < 20, senior = age >= 60;
  const k = 140 / h;                                     // 140 units tall, to scale
  const shoulder = (male ? 0.24 : 0.20) * h * (child ? 0.85 : 1);
  const hip = (male ? 0.16 : 0.21) * h * (child ? 1.15 : 1);
  const sw = Math.min(Math.max(shoulder / 2, 0.14 * h), 0.26 * h) * k;
  const hp = Math.min(Math.max(hip / 2, 0.13 * h), 0.24 * h) * k;
  const waist = hp * (male ? 0.92 : 0.8);
  const head = (child ? 0.085 : teen ? 0.068 : senior ? 0.062 : 0.058) * h * k;
  const cx = 50;
  const shoulderY = (child ? 0.24 : 0.18) * h * k;
  const waistY = 0.38 * h * k, hipY = 0.54 * h * k, feetY = 0.97 * h * k;
  const legGap = hp * 0.18;
  const torso = `M${cx - sw},${shoulderY} L${cx + sw},${shoulderY} L${cx + waist},${waistY} L${cx + hp},${hipY}`
    + ` L${cx + hp * 0.78},${feetY} L${cx + legGap},${feetY} L${cx},${hipY + 6} L${cx - legGap},${feetY}`
    + ` L${cx - hp * 0.78},${feetY} L${cx - hp},${hipY} L${cx - waist},${waistY} Z`;
  const id = a.avatar_id.replace(/[^A-Za-z0-9]/g, "");
  const top = male ? "#cfe0ff" : "#ffd3e2";
  const bottom = male ? "#b9ccf2" : "#f3b7cf";
  const skin = senior ? "#d8d2c8" : child ? "#ffe4c9" : "#dfe7f4";
  return `<svg class="avatar-photo avatar-figure fig-${male ? "m" : "f"}" viewBox="0 0 100 140"
      role="img" aria-label="your avatar, ${esc(sexWord(a.sex))}, ${Math.round(age)} years">
    <defs><linearGradient id="fg${id}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="${top}"/><stop offset="1" stop-color="${bottom}"/></linearGradient></defs>
    <circle cx="${cx}" cy="${head + 4}" r="${head}" fill="${skin}" stroke="#9aa8bf" stroke-width="0.6"/>
    <path d="${torso}" fill="url(#fg${id})" stroke="#9aa8bf" stroke-width="0.6"/>
    ${child ? `<circle cx="${cx}" cy="${head + 2}" r="${head * 0.55}" fill="none" stroke="#9aa8bf" stroke-width="0.4"/>` : ""}
  </svg>`;
}

const compareSet = new Set();   // output urls chosen for the 3D comparison
let lastOutputs = [];

function updateCompareBar() {
  const n = compareSet.size;
  $("compare-bar").classList.toggle("hidden", n === 0);
  $("compare-label").textContent = `${n} model${n === 1 ? "" : "s"} selected (2–4)`;
  $("compare-open").disabled = n < 2 || n > 4;
}

function pruneCompare(rows) {
  const urls = new Set(rows.map((o) => o.url));
  [...compareSet].forEach((u) => { if (!urls.has(u)) compareSet.delete(u); });
  updateCompareBar();
}

$("compare-open").addEventListener("click", () => {
  const items = lastOutputs
    .filter((o) => compareSet.has(o.url) && o.kind !== "walk" && o.kind !== "measurements")
    .slice(0, 4)
    .map((o) => ({ url: o.url, title: o.label }));
  if (items.length >= 2) popupCompare(items);
});
$("compare-clear").addEventListener("click", () => {
  compareSet.clear();
  document.querySelectorAll("[data-compare]").forEach((c) => { c.checked = false; });
  updateCompareBar();
});

async function refreshOutputs() {
  try {
    // the created avatar (Output 1) leads the section — newest first
    const avatars = [...(await api("/api/avatars"))].reverse();
    $("out-avatars").innerHTML = avatars.map((a, i) => {
      const m = a.measurements || {};
      return `<div class="avatar-card">
        ${avatarThumb(a)}
        <div>
          <b>Your avatar</b>${i === 0 ? ' <span class="badge">newest</span>' : ""}<br>
          <small>${sexWord(a.sex)} · ${ageWord(a.age)} · ${a.height || "?"} cm${m.weight ? ` · ${m.weight} kg` : ""} ·
            chest ${m.chest ?? "?"} · waist ${m.waist ?? "?"} · hip ${m.hip ?? "?"}</small>
          <div class="row">
            <button class="link" data-av-glb="${a.avatar_id}">View body (Output 1)</button>
            <button class="link" data-av-fit="${a.avatar_id}">Fit outfits on this avatar</button>
            <button class="link danger" data-av-del="${a.avatar_id}">Delete</button>
          </div>
        </div>
      </div>`;
    }).join("") || '<p class="hint">no avatar yet — build one on the Base or Video tab</p>';
    // "View body" is always the plain avatar — the file made for this avatar alone
    $("out-avatars").querySelectorAll("[data-av-glb]").forEach((b) =>
      b.addEventListener("click", () => popupGlb(`/api/avatars/${b.dataset.avGlb}/artifacts/avatar.glb`,
        "Your body — plain avatar, no outfit", "your body with no clothes on — drag to turn, pinch or scroll to zoom")));
    $("out-avatars").querySelectorAll("[data-av-fit]").forEach((b) =>
      b.addEventListener("click", () => {
        fitPreset = b.dataset.avFit;   // the select picks it up when the list lands
        document.querySelector('[data-screen="fit"]').click();
      }));
    $("out-avatars").querySelectorAll("[data-av-del]").forEach((b) =>
      b.addEventListener("click", async () => {
        if (!await confirmDanger("Delete this avatar and its files?", { title: "Delete this avatar?" })) return;
        try { await api(`/api/avatars/${b.dataset.avDel}`, { method: "DELETE" }); }
        catch (e) { alert(e.message); }
        refreshOutputs();
      }));

    // The permanent outputs history: every output ever made stays listed until it is
    // deleted. Each one opens in a popup window, downloads on its own, and its Delete
    // removes exactly that output. No ids are shown.
    const jobs = await api("/api/outputs");
    lastOutputs = jobs;
    pruneCompare(jobs);
    $("out-jobs").innerHTML = jobs.map((o) => {
      const when = o.created_at ? new Date(o.created_at).toLocaleString() : "";
      const size = o.size ? ` · ${(o.size / 1048576).toFixed(1)} MB` : "";
      const view3d = o.kind !== "walk" && o.kind !== "measurements";
      const view = o.kind === "walk" ? `data-mp4="${o.url}" data-title="${esc(o.label)}"`
        : o.kind === "measurements" ? `data-json="${o.url}"`
        : `data-glb="${o.url}" data-title="${esc(o.label)}"`;
      const thumb = o.thumbnail_url
        ? `<img class="outfit-thumb-small" alt="" src="${o.thumbnail_url}">` : "";
      const delTarget = o.kind === "outfit" && o.outfit_id
        ? `data-outfit-del="${o.outfit_id}"`
        : `data-file-del="${o.job_id}|${o.file}"`;
      const pick = view3d
        ? `<label class="compare-pick"><input type="checkbox" data-compare="${esc(o.url)}"
             ${compareSet.has(o.url) ? "checked" : ""}> Compare</label>` : "";
      return `<div class="row output-row">
        ${thumb}
        <div class="output-text">
          <button class="link" ${view}>${esc(o.label)}</button>
          <div class="hint">${esc(when)}${size}${o.job_status ? ` · ${esc(o.job_status)}` : ""}</div>
        </div>
        <a class="link" href="${o.url}" download>Download</a>
        ${pick}
        <button class="link danger" ${delTarget}>Delete</button>
      </div>`;
    }).join("") || '<p class="hint">no outputs yet — build an avatar, fit an outfit or build one from a photo</p>';
    $("out-jobs").querySelectorAll("[data-glb]").forEach((b) =>
      b.addEventListener("click", () => popupGlb(b.dataset.glb, b.dataset.title || "3D view")));
    $("out-jobs").querySelectorAll("[data-mp4]").forEach((b) =>
      b.addEventListener("click", () => popupVideo(b.dataset.mp4, b.dataset.title || "video")));
    $("out-jobs").querySelectorAll("[data-json]").forEach((b) =>
      b.addEventListener("click", async () => {
        const d = await api(b.dataset.json);
        say("base-result", "measurements", d);
        document.querySelector('[data-screen="base"]').click();
      }));
    $("out-jobs").querySelectorAll("[data-compare]").forEach((c) =>
      c.addEventListener("change", () => {
        if (c.checked) {
          if (compareSet.size >= 4) {
            c.checked = false;
            $("compare-label").textContent = "at most four models — remove one first";
            return;
          }
          compareSet.add(c.dataset.compare);
        } else compareSet.delete(c.dataset.compare);
        updateCompareBar();
      }));
    $("out-jobs").querySelectorAll("[data-file-del]").forEach((b) =>
      b.addEventListener("click", async () => {
        const [jobId, name] = b.dataset.fileDel.split("|");
        if (!await confirmDanger(`Delete ${name} from this run? This removes the file for good.`,
          { title: "Delete this output?" })) return;
        try {
          await api(`/api/jobs/${jobId}/artifacts/${name}`, { method: "DELETE" });
        } catch (e) { alert(e.message); }
        refreshOutputs();
      }));
    $("out-jobs").querySelectorAll("[data-outfit-del]").forEach((b) =>
      b.addEventListener("click", async () => {
        if (!await confirmDanger("Delete this outfit and its files?", { title: "Delete this outfit?" })) return;
        try { await api(`/api/gallery/${b.dataset.outfitDel}`, { method: "DELETE" }); }
        catch (e) { alert(e.message); }
        refreshOutputs();
      }));
  } catch (e) { $("out-jobs").innerHTML = `<p class="hint">${esc(e.message)}</p>`; }
}

/* ---------------------------------------------------------------- assets */
/* The garment library lives in this tab (owner, 24 Dec): the old `/page` route is gone.
   The gallery is rendered here from /api/gallery, with enterprise filters built from
   the assets' own attributes, three view types, pages, and the 2D / 3D popup. */
const assetsState = {
  rows: [], q: "", category: "", gender: "", age_group: "", wave: "", built: "", fabric: "",
  view: "grid", page: 1, per: 12,
};
const ASSET_VIEWS = [
  { key: "grid", label: "Grid" },
  { key: "list", label: "List" },
  { key: "pattern", label: "2D patterns" },
];

function assetFacets() {
  const uniq = (fn) => [...new Set(assetsState.rows.map(fn).filter(Boolean))].sort();
  return {
    category: uniq((r) => r.category),
    gender: uniq((r) => r.sex),
    age_group: uniq((r) => r.age_group),
    wave: uniq((r) => r.simulation_wave).sort((a, b) => Number(a) - Number(b)),
    fabric: uniq((r) => r.default_fabric),
  };
}

function renderAssetsFilters() {
  const f = assetFacets();
  const opt = (values, current, label) => `<option value="">${label}</option>`
    + values.map((v) => `<option value="${esc(v)}"${String(v) === String(current) ? " selected" : ""}>${esc(v)}</option>`).join("");
  $("ag-filters").innerHTML = `
    <input type="search" id="ag-q" placeholder="search garments" value="${esc(assetsState.q)}">
    <select id="ag-category">${opt(f.category, assetsState.category, "all categories")}</select>
    <select id="ag-gender">${opt(f.gender, assetsState.gender, "all genders")}</select>
    <select id="ag-age">${opt(f.age_group, assetsState.age_group, "all age groups")}</select>
    <select id="ag-wave">${opt(f.wave, assetsState.wave, "all waves")}</select>
    <select id="ag-fabric">${opt(f.fabric, assetsState.fabric, "all fabrics")}</select>
    <select id="ag-built">
      <option value=""${assetsState.built === "" ? " selected" : ""}>built & not built</option>
      <option value="1"${assetsState.built === "1" ? " selected" : ""}>built</option>
      <option value="0"${assetsState.built === "0" ? " selected" : ""}>not built</option>
    </select>
    <button type="button" class="link" id="ag-clear">Clear</button>`;
}

function filteredAssets() {
  const q = assetsState.q.toLowerCase();
  return assetsState.rows.filter((r) => {
    if (q && !`${r.name} ${r.category} ${r.outfit_id}`.toLowerCase().includes(q)) return false;
    if (assetsState.category && r.category !== assetsState.category) return false;
    if (assetsState.gender && r.sex !== assetsState.gender) return false;
    if (assetsState.age_group && r.age_group !== assetsState.age_group) return false;
    if (assetsState.wave && String(r.simulation_wave) !== String(assetsState.wave)) return false;
    if (assetsState.fabric && r.default_fabric !== assetsState.fabric) return false;
    if (assetsState.built === "1" && !r.built) return false;
    if (assetsState.built === "0" && r.built) return false;
    return true;
  });
}

function assetThumb(r, cls) {
  if (r.built && r.thumbnail) {
    return `<img class="${cls}" alt="${esc(r.name)}" loading="lazy"
      src="/api/gallery/${r.outfit_id}/artifacts/${r.thumbnail}">`;
  }
  return `<span class="${cls} ag-ph">${esc(r.category || "garment")}<br><small>picture on first pick</small></span>`;
}

function assetPatternImg(r, cls) {
  if (r.pattern) {
    return `<img class="${cls}" alt="2D sewing pattern marker — ${esc(r.name)}" loading="lazy"
      src="/api/gallery/${r.outfit_id}/artifacts/${r.pattern}">`;
  }
  return `<span class="${cls} ag-ph">2D pattern<br><small>drawn when built</small></span>`;
}

function assetTags(r) {
  const status = r.built
    ? (r.status === "needs_review" ? '<span class="tag warn">needs review</span>' : '<span class="tag">built</span>')
    : '<span class="tag dim">not built yet</span>';
  return `<div class="tags">${status}<span class="tag dim">wave ${esc(r.simulation_wave)}</span>
    <span class="tag dim">${esc(r.default_fabric)}</span></div>`;
}

function renderAssetsGrid() {
  const rows = filteredAssets();
  const pages = Math.max(1, Math.ceil(rows.length / assetsState.per));
  assetsState.page = Math.min(Math.max(1, assetsState.page), pages);
  const shown = rows.slice((assetsState.page - 1) * assetsState.per, assetsState.page * assetsState.per);
  $("ag-summary").textContent = rows.length
    ? `showing ${shown.length} of ${rows.length} garments · page ${assetsState.page} of ${pages}`
    : "no garment matches these filters";
  const actions = (r) => `<div class="row">
      <button type="button" class="link" data-ag-2d="${r.outfit_id}">2D</button>
      <button type="button" class="link" data-ag-3d="${r.outfit_id}">3D</button>
    </div>`;
  let html = "";
  if (assetsState.view === "grid") {
    html = `<div class="ag-grid-cards">` + shown.map((r) => `
      <article class="ag-card">
        <div class="ag-thumb">${assetThumb(r, "ag-img")}</div>
        <div class="ag-body"><b>${esc(r.name)}</b>
          <small>${esc(r.category)} · ${esc(r.sex)} · ${esc(String(r.age_group).replace(/_/g, " "))}</small>
          ${assetTags(r)}${actions(r)}</div>
      </article>`).join("") + `</div>`;
  } else if (assetsState.view === "list") {
    html = `<div class="ag-list">` + shown.map((r) => `
      <div class="ag-row">
        <div class="ag-row-thumb">${assetThumb(r, "ag-row-img")}</div>
        <div class="ag-row-text"><b>${esc(r.name)}</b>
          <small>${esc(r.category)} · ${esc(r.sex)} · ${esc(String(r.age_group).replace(/_/g, " "))} · wave ${esc(r.simulation_wave)} · ${esc(r.default_fabric)}</small>
          ${assetTags(r)}</div>
        ${actions(r)}
      </div>`).join("") + `</div>`;
  } else {
    html = `<div class="ag-grid-cards">` + shown.map((r) => `
      <article class="ag-card ag-pattern-card">
        <div class="ag-pattern-thumb">${assetPatternImg(r, "ag-pattern-img")}</div>
        <div class="ag-body"><b>${esc(r.name)}</b>
          <small>${esc(r.category)} · ${esc(r.sex)} · ${esc(String(r.age_group).replace(/_/g, " "))}</small>
          ${assetTags(r)}${actions(r)}</div>
      </article>`).join("") + `</div>`;
  }
  $("ag-grid").innerHTML = html || '<p class="hint">No garment matches these filters.</p>';
  const prev = assetsState.page > 1
    ? `<button type="button" class="link" data-ag-page="${assetsState.page - 1}">‹ Previous</button>` : "";
  const next = assetsState.page < pages
    ? `<button type="button" class="link" data-ag-page="${assetsState.page + 1}">Next ›</button>` : "";
  $("ag-pager").innerHTML = (prev || next)
    ? `<span class="hint">${prev}${next}</span>` : "";
}

async function refreshAssets() {
  try {
    assetsState.rows = await api("/api/gallery");
    renderAssetsFilters();
    renderAssetsGrid();
  } catch (e) {
    $("ag-grid").innerHTML = `<p class="hint">cannot load the garment library: ${esc(e.message)}</p>`;
  }
}

$("ag-filters").addEventListener("input", (e) => {
  if (e.target.id !== "ag-q") return;
  assetsState.q = e.target.value;
  assetsState.page = 1;
  renderAssetsGrid();
});
$("ag-filters").addEventListener("change", (e) => {
  const map = { "ag-category": "category", "ag-gender": "gender", "ag-age": "age_group",
    "ag-wave": "wave", "ag-fabric": "fabric", "ag-built": "built" };
  if (!(e.target.id in map)) return;
  assetsState[map[e.target.id]] = e.target.value;
  assetsState.page = 1;
  renderAssetsGrid();
});
$("ag-filters").addEventListener("click", (e) => {
  if (e.target.id !== "ag-clear") return;
  Object.assign(assetsState, { q: "", category: "", gender: "", age_group: "", wave: "", built: "", fabric: "", page: 1 });
  renderAssetsFilters();
  renderAssetsGrid();
});
$("ag-view").addEventListener("click", (e) => {
  const b = e.target.closest("[data-ag-view]");
  if (!b) return;
  assetsState.view = b.dataset.agView;
  document.querySelectorAll("#ag-view button").forEach((x) => x.classList.toggle("active", x === b));
  renderAssetsGrid();
});
$("ag-pager").addEventListener("click", (e) => {
  const b = e.target.closest("[data-ag-page]");
  if (!b) return;
  assetsState.page = Number(b.dataset.agPage);
  renderAssetsGrid();
});
$("ag-grid").addEventListener("click", (e) => {
  const id2 = e.target.closest("[data-ag-2d]");
  const id3 = e.target.closest("[data-ag-3d]");
  if (id2) openAssetPopup(id2.dataset.ag2d, "2d");
  else if (id3) openAssetPopup(id3.dataset.ag3d, "3d");
});

/* the asset popup: 2D sewing pattern (fits its window) or the 3D garment */
let assetPopup = { id: null, mode: "2d" };

function openAssetPopup(id, mode) {
  assetPopup = { id, mode };
  renderAssetPopup();
}

async function renderAssetPopup() {
  const { id, mode } = assetPopup;
  let o;
  try { o = await api(`/api/gallery/${encodeURIComponent(id)}`); }
  catch (e) { openPopup("garment", null).innerHTML = `<p class="hint">cannot load: ${esc(e.message)}</p>`; return; }
  const dl = mode === "3d"
    ? (o.preview ? `/api/gallery/${id}/artifacts/${o.preview}` : null)
    : (o.pattern ? `/api/gallery/${id}/artifacts/${o.pattern}` : null);
  const body = openPopup(o.name, dl);
  body.innerHTML = `<div class="seg" id="ag-pop-tabs">
      <button type="button" data-mode="2d" class="${mode === "2d" ? "active" : ""}">2D pattern</button>
      <button type="button" data-mode="3d" class="${mode === "3d" ? "active" : ""}">3D garment</button>
    </div><div id="ag-pop-content"></div>`;
  body.querySelectorAll("#ag-pop-tabs button").forEach((b) =>
    b.addEventListener("click", () => { assetPopup.mode = b.dataset.mode; renderAssetPopup(); }));
  const content = body.querySelector("#ag-pop-content");
  if (mode === "3d") {
    if (!o.preview) {
      content.innerHTML = '<p class="hint">The 3D garment is not drawn yet — it is drawn the first time the garment is picked in the Fit tab.</p>';
      return;
    }
    if (!customElements.get("model-viewer")) {
      content.innerHTML = `<p class="hint">${MODEL_VIEWER_NOTE}</p>`;
      return;
    }
    content.innerHTML = `<model-viewer src="/api/gallery/${id}/artifacts/${esc(o.preview)}"
        camera-controls touch-action="pan-y" alt="3D garment" auto-rotate
        style="width:100%;height:60vh"></model-viewer>
      <p class="hint">Drag to turn the garment, pinch or scroll to zoom.</p>`;
    return;
  }
  renderPatternContent(content, o, id);
}

/* the 2D sheet: the pattern SVG is always contained in its window (owner, 24 Dec) */
function renderPatternContent(box, o, id) {
  if (!o.pattern) {
    box.innerHTML = '<p class="hint">The 2D pattern is not drawn yet — it is drawn when the garment is built.</p>';
    return;
  }
  const sh = o.sheet || {};
  const cloths = sh.cloths || [];
  const layouts = cloths.map((c) => `<tr><td>${esc(c.piece)}</td><td>${esc(c.fabric)}</td>
    <td>${Object.keys(c.finished_cm || {}).length} measured lines</td></tr>`).join("");
  const cutRows = cloths.map((c) => Object.entries(c.finished_cm || {}).map(([k, v]) =>
    `<tr><td>${esc(c.piece)}</td><td>${esc(k.replace(/_/g, " "))}</td><td>${esc(v)} cm</td></tr>`).join("")).join("");
  const size = sh.size || {};
  const sizeRows = ["chest", "waist", "hip"].map((k) => size[k + "_cm"]
    ? `<tr><td>${k}</td><td>${esc(size[k + "_cm"][0])} – ${esc(size[k + "_cm"][1])} cm</td></tr>` : "").join("");
  box.innerHTML = `
    <h3>2D Sewing Pattern Marker (100% Scale)</h3>
    <div class="pattern-holder">
      <img src="/api/gallery/${id}/artifacts/${esc(o.pattern)}"
           alt="2D sewing pattern marker at 100% scale — ${esc(o.name)}">
    </div>
    <p class="hint">The pattern is fitted inside this window. Printed at 100% scale the pieces are the true size of the garment — check one square against a ruler before cutting.</p>
    <h3>Cut Piece Layouts</h3>
    <table><tr><th>Piece</th><th>Fabric</th><th>Measured</th></tr>${layouts || '<tr><td colspan="3">no piece list yet</td></tr>'}</table>
    <h3>Seam Allowances</h3>
    <table><tr><th>Seam</th><th>Allowance</th></tr>
      <tr><td>Side, shoulder and sleeve seams</td><td>1.0 cm</td></tr>
      <tr><td>Hems</td><td>3.0 cm</td></tr>
      <tr><td>Neck and armhole edges</td><td>0.8 cm</td></tr></table>
    <p class="hint">Studio standard, added to every edge when the fabric is cut. The drawn outline is the finished shape.</p>
    <h3>Measurement Specs for Cutting</h3>
    <table><tr><th>Piece</th><th>Point</th><th>Finished size</th></tr>${cutRows || '<tr><td colspan="3">no measurements yet</td></tr>'}</table>
    <h3>Measurement Specs for Stitching</h3>
    <table><tr><th>Size</th><th>Body range</th></tr>
      <tr><td>Tier</td><td>${esc(size.label || size.tier || "")} (height ${esc(size.height_cm ?? "")} cm)</td></tr>${sizeRows}</table>
    <p class="hint">Stitch to these finished sizes. Sew the seams with a 1.0 cm allowance and press each seam before the next is joined.</p>`;
}

/* ---------------------------------------------------------------- boot */
// The 3D viewer is a CDN component. On a fully offline LAN it may not load — the popup
// says so when a 3D view is opened, and the Download link always works. It is not an
// alert: the bottom bar is for real job and start problems only.
renderAlert();
