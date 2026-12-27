/* FitMe AI — the thin mobile client (Sprint 10, refined in Sprint 18).
   Screens: base, video capture, outfit photo, fit mode, jobs, outputs, assets.
   Zero ML/3D compute runs here: every number, mesh and frame is produced on the local
   server through /api. This file only fetches, uploads and renders results. */

const $ = (id) => document.getElementById(id);
const api = async (path, options) => {
  const r = await fetch(path, options);
  const text = await r.text();
  let data;
  try { data = JSON.parse(text); } catch { data = { raw: text }; }
  if (!r.ok) throw new Error(data.error || `${r.status} ${path}`);
  return data;
};

// Native dialog with the application's glass styling; destructive actions always require confirmation.
function appDialog(message, {confirm = false, title = confirm ? "Please confirm" : "Notice"} = {}) {
  return new Promise(resolve => {
    const dialog=$("app-message"), ok=$("app-message-ok"), cancel=$("app-message-cancel");
    $("app-message-title").textContent=title; $("app-message-text").textContent=message;
    cancel.hidden=!confirm; ok.textContent=confirm?"Delete":"OK";
    let accepted=false;
    const finish=()=>{dialog.removeEventListener("close",finish);resolve(accepted);};
    ok.onclick=()=>{accepted=true;dialog.close();}; cancel.onclick=()=>dialog.close();
    dialog.addEventListener("close",finish); dialog.showModal();
  });
}
const appNotice = message => appDialog(String(message));
const appConfirm = message => appDialog(message, {confirm:true});

document.querySelectorAll('[data-view-target]').forEach(button=>button.addEventListener('click',()=>{
  const target=$(button.dataset.viewTarget);target.dataset.view=button.dataset.view;
  document.querySelectorAll(`[data-view-target="${button.dataset.viewTarget}"]`).forEach(item=>item.setAttribute('aria-pressed',String(item===button)));
}));

/* ---------------------------------------------------------------- screens */
const ALERT_SCREENS = ["base", "video", "outfit", "fit"];

document.querySelectorAll("body > nav button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("body > nav button").forEach((x) => x.classList.remove("active"));
  document.querySelectorAll(".screen").forEach((x) => x.classList.remove("active"));
  b.classList.add("active");
  $(`screen-${b.dataset.screen}`).classList.add("active");
  if (b.dataset.screen === "jobs") refreshJobs();
  if (b.dataset.screen === "outputs") refreshOutputs();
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
   needs review or broke). It shows on Base, Video, Outfit and Fit — nowhere else. */
let alertState = null;   // {text, jobId}

function raiseAlert(text, jobId = null) {
  alertState = { text, jobId };
  renderAlert();
}

function renderAlert() {
  const active = (document.querySelector("body > nav button.active") || {}).dataset || {};
  const show = !!alertState && ALERT_SCREENS.includes(active.screen);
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
  const body = {
    sex: $("base-sex").value,
    age: Number($("base-age").value),
    height: Number($("base-height").value),
  };
  if ($("base-unit").value === "in") body.height = body.height * 2.54; // the API takes cm
  if ($("base-weight").value) body.weight = Math.round(weightKg() * 10) / 10;
  try {
    say("base-result", "building Output 1 …");
    const a = await api("/api/avatars", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    say("base-result", "your avatar is ready", { artifacts: a.artifacts });
  } catch (e) {
    say("base-result", `could not build: ${e.message}`);
    raiseAlert(`the avatar could not be built: ${e.message}`);
  }
});

/* ---------------------------------------------------------------- video */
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

function fitAvatarOptions(avatars) {
  fitAvatarsCache = avatars;
  const sel = $("fit-avatar");
  sel.innerHTML = avatars.map((a) =>
    `<option value="${a.avatar_id}">${sexWord(a.sex)}, ${a.height} cm — ${ageWord(a.age)}</option>`).join("")
    || '<option value="">no avatar yet — build one on the Base or Video tab</option>';
  $("fit-avatar-note").textContent = `${avatars.length} avatar(s)`;
  if (fitPreset) {
    if (avatars.some((a) => a.avatar_id === fitPreset)) sel.value = fitPreset;
    else $("fit-avatar-note").textContent += " — that avatar is not in the list";
    fitPreset = null;
  }
  renderEaseInputs();
  suggestWalkType();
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
    `<option value="${o.outfit_id}">${o.name} (${o.category})${o.built ? "" : " — picture on first pick"}</option>`).join("")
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
      return `<span class="swatch" style="background:${colour}" title="${label}"></span>${label}`;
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
    box.innerHTML = `<p class="hint">cannot load this outfit: ${e.message}</p>`; return; } }
  const swatches = outfitSwatches(row.spec);
  const facts = `<b>${row.name}</b><br><small>${row.category || ""} ${row.sex || ""} ${row.age_group || ""}</small>`;
  const paint = (inner) => { if (token === fitPreviewToken) box.innerHTML = inner; };
  if (row.built && row.thumbnail) {
    paint(`${facts}<br><img class="outfit-thumb" alt="${row.name}" src="/api/gallery/${row.outfit_id}/artifacts/${row.thumbnail}">`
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
      + `<p class="hint">no picture yet — it could not be started: ${e.message}</p>`);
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
          + `<p class="hint">the picture could not be drawn: ${now.preview_state}</p>`);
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
  const { palette, fabrics } = paletteCatalogue;
  $("fit-palette").innerHTML = `<button type="button" class="swatch-pick${fitLook.palette ? "" : " on"}" data-pal="">Garment's own</button>`
    + palette.map((c) => `<button type="button" class="swatch-pick${fitLook.palette === c.id ? " on" : ""}"
        data-pal="${c.id}" title="${c.name} ${c.hex}"><span class="swatch" style="background:${c.hex}"></span>${c.name}</button>`).join("");
  $("fit-fabric").innerHTML = '<option value="">Garment\'s own fabric</option>'
    + fabrics.map((f) => `<option value="${f.fabric}"${fitLook.fabric === f.fabric ? " selected" : ""}>${f.name} — ${f.fibre}</option>`).join("");
  $("fit-fabric-chart").innerHTML = `<table class="chart"><tr><th>Fabric</th><th>Fibre</th><th>Weight</th><th>Drape</th><th>Stretch</th><th>Care</th><th>Typical use</th></tr>`
    + fabrics.map((f) => `<tr class="${fitLook.fabric === f.fabric ? "on" : ""}"><td>${f.name}</td><td>${f.fibre}</td>
        <td>${f.weight_gsm} g/m²</td><td>${f.drape}</td><td>${f.stretch}</td><td>${f.care}</td><td>${f.use}</td></tr>`).join("")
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
  }).catch((e) => {
    $("fit-outfit").innerHTML = '<option value="">cannot load outfits</option>';
    $("fit-outfit-note").textContent = `cannot load outfits: ${e.message}`;
  });
  loadWalkAssetsIntoFit();
  loadLookCatalogue();
  syncFitMode();
}

/* Ramp walk assets in the Fit screen. A reusable walk type appears in the list only
   once its cache exists (owner, 24 Dec) — an unbuilt type is never offered. */
let fitStagesCache = [];
let fitWalksCache = [];

async function loadWalkAssetsIntoFit() {
  try {
    fitStagesCache = await api("/api/stages");
    $("fit-stage").innerHTML = fitStagesCache.map((st) =>
      `<option value="${st.stage_id}">${st.name}${st.default ? " — default, cached" : ""}</option>`).join("");
    $("fit-stage-note").textContent = fitStagesCache.length
      ? `${fitStagesCache.length} stage(s) cached — a selected stage is reused, not rebuilt`
      : "no stages — the default ramp is used";
  } catch (e) {
    $("fit-stage").innerHTML = '<option value="white_cyclorama">Minimalist White Cyclorama Stage</option>';
    $("fit-stage-note").textContent = `cannot load stages: ${e.message}`;
  }
  try {
    fitWalksCache = (await api("/api/walks")).filter((w) => w.built);
    $("fit-walk-type").innerHTML = '<option value="">Automatic — match this avatar\'s sex and age</option>'
      + fitWalksCache.map((w) =>
        `<option value="${w.type_id}">${w.name || w.type_id} — cached, reused</option>`).join("");
    suggestWalkType();
  } catch (e) {
    $("fit-walk-type").innerHTML = '<option value="">Automatic</option>';
    $("fit-walk-type-note").textContent = `cannot load walk types: ${e.message}`;
  }
}

function suggestWalkType() {
  // When the avatar changes, preselect its matching walk category if it is already
  // cached. Each category carries its own sex (null = unisex) and age range.
  const avatar = fitAvatarsCache.find((a) => a.avatar_id === $("fit-avatar").value);
  const sel = $("fit-walk-type");
  if (!avatar) return;
  const age = Number(avatar.age || 30);
  const sex = String(avatar.sex || "female");
  const fits = (w) => (!w.sex || w.sex === sex) && age >= w.min_age && age <= w.max_age;
  const match = fitWalksCache.find(fits);
  if (match) {
    sel.value = match.type_id;
    $("fit-walk-type-note").textContent = `${match.name || match.type_id} is cached — it will be reused`;
  } else {
    sel.value = "";
    $("fit-walk-type-note").textContent =
      "no cached walk for this avatar yet — the job walks it with the matching ramp style";
  }
}

$("fit-filter").addEventListener("input", () => fitOutfitOptions(fitGalleryCache));
$("fit-outfit").addEventListener("change", () => showFitOutfitPreview());
$("fit-avatar").addEventListener("change", () => {
  suggestWalkType();
  renderEaseInputs();
  fitOutfitOptions(fitGalleryCache);   // a new avatar means a new valid-garment list
});
$("fit-outfit-all").addEventListener("change", () => fitOutfitOptions(fitGalleryCache));
$("fit-mode").addEventListener("change", syncFitMode);
/* the walk length belongs to the ramp-walk video only (owner, 24 Dec) */
$("fit-walk").addEventListener("change", () => { $("fit-seconds-box").hidden = !$("fit-walk").checked; });

$("fit-start").addEventListener("click", async () => {
  const avatarId = $("fit-avatar").value;
  const outfitId = $("fit-outfit").value;
  if (!avatarId || !outfitId) {
    say("fit-result", "pick an avatar and an outfit");
    return raiseAlert("pick an avatar and an outfit first");
  }
  try {
    say("fit-result", "starting…");
    const [avatars, gallery] = await Promise.all([api("/api/avatars"), api("/api/gallery")]);
    const avatar = avatars.find((a) => a.avatar_id === avatarId);
    const outfit = gallery.find((o) => o.outfit_id === outfitId);
    const walk = $("fit-walk").checked;
    const req = {
      workflow: "C", avatar: avatar.folder, mode: $("fit-mode").value,
      video: walk, stage_id: $("fit-stage").value || "white_cyclorama",
    };
    if (walk) req.seconds = Number($("fit-seconds").value);
    if ($("fit-walk-type").value) req.walk_type = $("fit-walk-type").value;
    // The API may hand `spec` back already parsed — never assume a string.
    const spec = typeof outfit.spec === "string" ? JSON.parse(outfit.spec) : outfit.spec;
    if (spec) req.spec = spec;
    req.outfit = outfit.outfit_id;   // the agent fits by catalogue id when it exists
    req.variant = outfit.variant || ""; // there, and falls back to the spec otherwise
    req.name = outfit.name;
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
  } catch (e) {
    say("fit-result", `could not start: ${e.message}`);
    raiseAlert(`the fitting could not be started: ${e.message}`);
  }
});

/* ---------------------------------------------------------------- 10.1: jobs */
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

function renderJobList(jobs) {
  const fmtTime = (ts) => new Date(ts * 1000)
    .toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  const fmtDur = (s) => s >= 3600 ? `${Math.floor(s / 3600)}h ${Math.round(s % 3600 / 60)}m`
    : s >= 60 ? `${Math.floor(s / 60)}m ${Math.round(s % 60)}s`
    : `${Math.max(0, Math.round(s))}s`;
  $("job-list").innerHTML = jobs.map((j) => {
    const [pct, label, cls] = progressOf(j);
    const active = !TERMINAL.includes(j.status);
    const st = jobState[j.job_id];
    const started = j.started_at || j.created_at;
    const dur = (j.finished_at || Date.now() / 1000) - started;
    const when = started
      ? `started ${fmtTime(started)} · ${active ? "running " : "took "}${fmtDur(dur)}`
      : "";
    return `<li class="card" data-job="${j.job_id}">
      <b>${j.template}</b> — ${j.status} <span class="pct">${Math.round(pct)}%</span>
      <div class="bar ${cls}"><div class="fill" style="width:${pct}%"></div></div>
      <small class="stage">${label}${st && st.live ? ` — ${st.live}` : ""}</small><br>
      <small>${j.job_id}</small><br><small class="stage">${when}</small>
      <div class="row">
        <button class="link" data-log>Log</button>
        ${active ? '<button class="link" data-cancel>Cancel</button>' : ""}
        <button class="link danger" data-del>Delete</button>
      </div></li>`;
  }).join("") || "<li>nothing yet</li>";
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
  box.innerHTML = visible.map((e) => `<div class="log-line">${fmtLog(e)}</div>`).join("")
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
    catch (err) { await appNotice(err.message); }
    return refreshJobs();
  }
  if (btn && btn.dataset.del !== undefined) {
    if (!await appConfirm(`Delete ${id} and all its files?`)) return;
    try { await api(`/api/jobs/${id}`, { method: "DELETE" }); }
    catch (err) { await appNotice(err.message); }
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
  } catch (e) { $("job-list").innerHTML = `<li>${e.message}</li>`; }
}
$("jobs-delete-all").addEventListener("click", async () => {
  if (!await appConfirm("Delete all finished jobs and their files, including their outputs? Running and queued jobs will be kept. This cannot be undone.")) return;
  try {
    const result=await api("/api/jobs", {method:"DELETE"});
    await appNotice(`Deleted ${result.deleted.length} jobs. Kept ${result.skipped_active.length} active jobs.${result.errors.length ? ` ${result.errors.length} deletions failed.` : ""}`);
  } catch(e) { await appNotice(e.message); }
  await refreshJobs();
});
$("outputs-delete-all").addEventListener("click", async () => {
  if (!await appConfirm("Delete all listed output files? Shared gallery 3D previews may also disappear. Avatar records and job logs are kept; outputs of active jobs are skipped. This cannot be undone.")) return;
  try {
    const result=await api("/api/outputs", {method:"DELETE"});
    await appNotice(`Deleted ${result.deleted.length} outputs. Kept ${result.skipped_active.length} active-job outputs.${result.errors.length ? ` ${result.errors.length} deletions failed.` : ""}`);
  } catch(e) { await appNotice(e.message); }
  await refreshOutputs();
});
setInterval(() => { if ($("screen-jobs").classList.contains("active")) refreshJobs(); }, 5000);

/* Eleven intended garment stages are shown separately from recorded job activity.
   The server does not report individual completion status for those stages. */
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
  if ((log.stage_guide || []).length) {
    out.push("", "Recorded job activity");
    log.stage_guide.forEach((s) => out.push(`${s.n}. ${s.title}`,
      `   ${s.activity ? `Related activity: ${s.activity.title} — ${s.activity.status} — ${s.activity.detail || ""}` : "No stage-specific activity recorded"}`,
      `   Input: ${s.input}`, `   Available job input: ${(s.actual_inputs || []).join(", ") || "Not available"}`,
      `   Intended output: ${s.output}`, `   Available output: ${(s.artifacts || []).join(", ") || "None yet"}`));
  }
  out.push("", "Recorded operations");
  (log.steps || []).forEach((s) => {
    out.push("", `${s.n}. ${s.title} — ${s.status}${s.seconds != null ? ` — ${fmtSecs(s.seconds)}` : ""}`);
    if (s.detail) out.push(`   ${s.detail}`);
    (s.items || []).forEach((it) => out.push(`   - ${it.source === "cached" ? "used cached" : "created"}: ${it.label}${it.seconds != null ? ` (${fmtSecs(it.seconds)})` : ""}`));
    (s.errors || []).forEach((er) => out.push(`   ERROR: ${er}`));
  });
  (log.errors || []).forEach((er) => out.push(`ERROR: ${er}`));
  (log.recommendations || []).forEach((advice) => out.push(`FIX: ${advice}`));
  out.push("", "Raw event stream");
  (j.events || []).forEach((e) => out.push(`${e.at ?? ""}  ${e.status}  ${e.detail || ""}`));
  return out.join("\n");
}

const escapeLogHtml = (text) => String(text ?? "").replace(/[&<>"']/g, (c) => ({
  "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"
})[c]);

async function jobLogHtml(jobId) {
  const [log, j] = await Promise.all([api(`/api/jobs/${jobId}/log`), api(`/api/jobs/${jobId}`)]);
  const guide = (log.stage_guide || []).map((s) => `
    <li class="jlog-guide-stage">
      <span class="jlog-guide-number">${escapeLogHtml(s.n)}</span>
      <div><h5>${escapeLogHtml(s.title)}</h5>
        <p class="jlog-stage-activity">${s.activity ? `Related activity: ${escapeLogHtml(s.activity.title)} — ${escapeLogHtml(s.activity.status)} · ${escapeLogHtml(s.activity.detail)}` : "No stage-specific activity recorded"}</p>
        <p><strong>Input</strong> ${escapeLogHtml(s.input)}</p>
        <p><strong>Available job input</strong> ${escapeLogHtml((s.actual_inputs || []).join(", ") || "Not available")}</p>
        <p><strong>Intended output</strong> ${escapeLogHtml(s.output)}</p>
        <div class="jlog-stage-files">${(s.artifacts || []).length ? s.artifacts.map(f => `<button type="button" data-stage-preview="${escapeLogHtml(f)}" data-job-id="${escapeLogHtml(jobId)}">Preview ${escapeLogHtml(f)}</button>`).join("") : "Output preview: not available yet"}</div></div>
    </li>`).join("");
  const steps = (log.steps || []).map((s) => {
    const [txt, cls] = STEP_PILL[s.status] || [s.status, "skip"];
    const items = (s.items || []).map((it) =>
      `<li class="jlog-item">
         <span class="src-tag ${it.source === "cached" ? "src-cached" : "src-created"}">${it.source === "cached" ? "used cached" : "created"}</span>
         <span class="jlog-item-label">${it.label}</span>
         <span class="jlog-time">${fmtSecs(it.seconds)}</span></li>`).join("");
    const errs = (s.errors || []).map((er) =>
      `<div class="jlog-error">${String(er).replace(/</g, "&lt;")}</div>`).join("");
    return `<div class="jlog-step st-${cls}">
      <div class="jlog-rail"><span class="jlog-dot"></span></div>
      <div class="jlog-body">
        <div class="jlog-head">
          <span class="jlog-n">${s.n}</span><b>${s.title}</b>
          <span class="pill ${cls}">${txt}</span>
          <span class="jlog-time">${fmtSecs(s.seconds)}</span>
        </div>
        <div class="jlog-detail">${s.detail || ""}</div>
        ${items ? `<ul class="jlog-items">${items}</ul>` : ""}
        ${errs ? `<div class="jlog-errors">${errs}</div>` : ""}
      </div>
    </div>`;
  }).join("");
  const jobErrs = (log.errors || []).map((er) =>
    `<div class="jlog-error">${String(er).replace(/</g, "&lt;")}</div>`).join("");
  const advice = (log.recommendations || []).map((text) =>
    `<div class="jlog-detail">${String(text).replace(/&/g, "&amp;").replace(/</g, "&lt;")}</div>`).join("");
  const files = (j.artifacts || []).map((f) =>
    `<a class="jlog-file" href="/api/jobs/${jobId}/artifacts/${f}" download>${f}</a>`).join("");
  const raw = (j.events || []).map((e) =>
    `<div class="log-line">${e.at ?? ""}  ${e.status}  ${String(e.detail || "").replace(/</g, "&lt;")}</div>`).join("");
  copyBuf[jobId] = logAsText(jobId, log, j);
  return `<div class="jlog">
    <div class="jlog-top">
      <h3>Pipeline log — ${jobId}</h3>
      <button class="link jlog-copy" data-copy-log="${jobId}">Copy log</button>
      <div class="jlog-meta">
        <span class="pill ${log.status === "DONE" ? "ok" : TERMINAL.includes(log.status) && log.status !== "NEEDS_REVIEW" && log.status !== "CANCELLED" ? "fail" : log.status === "RUNNING" ? "run" : "pending"}">${log.status}</span>
        ${log.workflow ? `<span class="jlog-chip">workflow ${log.workflow}</span>` : `<span class="jlog-chip">${log.template || "job"}</span>`}
        ${log.seconds != null ? `<span class="jlog-chip">total ${fmtSecs(log.seconds)}</span>` : ""}
      </div>
    </div>
    ${guide ? `<section class="jlog-guide" aria-label="Recorded job activity">
      <h4>Recorded job activity</h4>
      <ol>${guide}</ol></section>` : ""}
    <details class="jlog-operations"><summary>Recorded operations</summary>${steps}</details>
    ${jobErrs ? `<div class="jlog-errors jlog-errors-job"><b>Errors in this run</b>${jobErrs}</div>` : ""}
    ${advice ? `<div class="jlog-errors"><b>Suggested fixes</b>${advice}</div>` : ""}
    ${files ? `<div class="jlog-files"><b>Files made by this run</b><div class="jlog-file-row">${files}</div></div>` : ""}
    <details class="spec jlog-raw"><summary>raw event stream (for deep debugging)</summary>
      <div class="log-lines">${raw || '<div class="log-line">no events</div>'}</div></details>
  </div>`;
}

/* one delegated listener for the panel's Copy button */
$("job-detail").addEventListener("click", (e) => {
  const preview = e.target.closest("[data-stage-preview]");
  if (preview) {
    const file = preview.dataset.stagePreview;
    const url = `/api/jobs/${encodeURIComponent(preview.dataset.jobId)}/artifacts/${encodeURIComponent(file)}`;
    if (file.endsWith(".glb")) popupGlb(url, file);
    else if (file.endsWith(".mp4")) popupVideo(url, file);
    else if (/\.(svg|png|jpe?g|webp)$/i.test(file)) {
      const body = openPopup(file, url), img = document.createElement("img");
      img.src = url; img.alt = `Preview of ${file}`; img.style.cssText = "display:block;max-width:100%;max-height:65vh;margin:auto"; body.append(img);
    } else window.open(url, "_blank", "noopener");
    return;
  }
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
  try {
    const html = await jobLogHtml(jobId);
    lastLogHtml = html;
    $("job-detail").innerHTML = html;
  } catch (e) {
    $("job-detail").innerHTML = `<p class="hint">could not read the pipeline log: ${e.message}</p>`;
  }
}

async function refreshSelectedJob() {
  if (!selectedJobId) return;
  try {
    const html = await jobLogHtml(selectedJobId);
    if (html !== lastLogHtml) {   // only redraw when something actually changed
      const detailsOpen = Array.from($("job-detail").querySelectorAll("details"), el => el.open);
      lastLogHtml = html;
      $("job-detail").innerHTML = html;
      $("job-detail").querySelectorAll("details").forEach((el, i) => { el.open = !!detailsOpen[i]; });
    }
  } catch { /* keep the last log on screen */ }
}

/* ---------------------------------------------------------------- popup window */
/* Every 3D view, video and pattern opens in this popup (owner, 24 Dec): the Fit tab,
   the Outputs tab and the Assets tab each show their own things in it. A fresh viewer
   is made for each open, so no earlier model can linger in it. */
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

/* ---------------------------------------------------------------- outputs */
/* A plain avatar thumbnail (owner, 24 Dec): the body's own picture when one exists,
   otherwise a drawn figure in the avatar's proportions — never a letters placeholder. */
function avatarThumb(a) {
  const img = (a.artifacts || []).find((f) => /\.(jpe?g|png|webp)$/i.test(f));
  if (img) return `<img class="avatar-photo" alt="your avatar" src="/api/avatars/${a.avatar_id}/artifacts/${img}">`;
  const m = a.measurements || {};
  const h = Number(a.height) || 170;
  const k = 140 / h;                                  // 140 units tall, to scale
  const sw = Math.min(Math.max((Number(m.shoulder_width) || 0.23 * h) / 2, 0.15 * h), 0.24 * h) * k;
  const hip = Math.min(Math.max((Number(m.hip) || 0.9 * h) / (2 * Math.PI), 0.14 * h), 0.22 * h) * k;
  const waist = hip * 0.82;
  const r = 0.055 * h * k;                            // head radius
  const cx = 50;
  const shoulderY = 0.18 * h * k, waistY = 0.36 * h * k, hipY = 0.52 * h * k, feetY = 0.97 * h * k;
  const legGap = hip * 0.18;
  const torso = `M${cx - sw},${shoulderY} L${cx + sw},${shoulderY} L${cx + waist},${waistY} L${cx + hip},${hipY}`
    + ` L${cx + hip * 0.78},${feetY} L${cx + legGap},${feetY} L${cx},${hipY + 6} L${cx - legGap},${feetY}`
    + ` L${cx - hip * 0.78},${feetY} L${cx - hip},${hipY} L${cx - waist},${waistY} Z`;
  return `<svg class="avatar-photo avatar-figure" viewBox="0 0 100 140" role="img" aria-label="your avatar">
    <defs><linearGradient id="fg${a.avatar_id.replace(/[^A-Za-z0-9]/g, "")}" x1="0" y1="0" x2="0" y2="1">
      <stop offset="0" stop-color="#ffffff"/><stop offset="1" stop-color="#d9e2f0"/></linearGradient></defs>
    <circle cx="${cx}" cy="${r + 3}" r="${r}" fill="#cfd8e6"/>
    <path d="${torso}" fill="#cfd8e6" stroke="#9aa8bf" stroke-width="0.6"/></svg>`;
}

// Compare independent GLB outputs without modifying or replacing the originals.
const compareModels = new Map();
function updateCompareControls() {
  const count = compareModels.size;
  $("compare-count").textContent = `${count} of 4 selected${count === 1 ? " — select at least one more" : ""}`;
  $("compare-open").disabled = count < 2 || count > 4;
  document.querySelectorAll('[data-compare-url]').forEach((input) => {
    input.checked = compareModels.has(input.dataset.compareUrl);
    input.disabled = count >= 4 && !input.checked;
  });
}
function addCompareControl(container, model) {
  const label = document.createElement("label");label.className = "compare-choice";
  const input = document.createElement("input");input.type = "checkbox";
  input.dataset.compareUrl = model.url;input.setAttribute("aria-label", `Select ${model.title} for comparison`);
  input.checked = compareModels.has(model.url);
  input.addEventListener("change", () => {
    if (input.checked && compareModels.size < 4) compareModels.set(model.url, model);
    else if (!input.checked) compareModels.delete(model.url);
    updateCompareControls();
  });
  label.append(input, document.createTextNode("Compare"));container.replaceChildren(label);
}
$("compare-open").addEventListener("click", () => {
  if (compareModels.size < 2 || compareModels.size > 4) return;
  const body = openPopup("Compare 3D models", null);
  const hint = document.createElement("p");hint.className = "hint";
  hint.textContent = "Drag or zoom each model independently. Models are not aligned to a shared scale.";
  body.append(hint);
  const grid = document.createElement("div");grid.className = "compare-grid";
  for (const model of compareModels.values()) {
    const card = document.createElement("section");card.className = "compare-model";
    const title = document.createElement("h3");title.textContent = model.title;card.append(title);
    if (customElements.get("model-viewer")) {
      const viewer = document.createElement("model-viewer");viewer.src = model.url;
      viewer.setAttribute("camera-controls", "");viewer.setAttribute("touch-action", "pan-y");
      viewer.setAttribute("alt", model.title);
      viewer.addEventListener("error", () => {
        const error = document.createElement("p");error.className = "hint";
        error.textContent = "This model could not be loaded.";card.append(error);
      }, {once: true});
      card.append(viewer);
    } else {
      const note = document.createElement("p");note.className = "hint";note.textContent = MODEL_VIEWER_NOTE;card.append(note);
    }
    const download = document.createElement("a");download.href = model.url;
    download.setAttribute("download", "");download.className = "link";download.textContent = "Download";card.append(download);
    grid.append(card);
  }
  body.append(grid);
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
          <b>${sexWord(a.sex) === "male" ? "Male" : "Female"} avatar</b>${i === 0 ? ' <span class="badge">newest</span>' : ""}<br>
          <small>${sexWord(a.sex)} · ${ageWord(a.age)} · ${a.height || "?"} cm${m.weight ? ` · ${m.weight} kg` : ""} ·
            chest ${m.chest ?? "?"} · waist ${m.waist ?? "?"} · hip ${m.hip ?? "?"}</small>
          <div class="row">
            <button class="link" data-av-glb="${a.avatar_id}">View body (Output 1)</button>
            <span data-compare-avatar-index="${i}"></span>
            <button class="link" data-av-fit="${a.avatar_id}">Fit outfits on this avatar</button>
            <button class="link danger" data-av-del="${a.avatar_id}">Delete</button>
          </div>
        </div>
      </div>`;
    }).join("") || '<p class="hint">no avatar yet — build one on the Base or Video tab</p>';
    $("out-avatars").querySelectorAll("[data-compare-avatar-index]").forEach((slot) => {
      const a = avatars[Number(slot.dataset.compareAvatarIndex)];
      if (!a || !(a.artifacts || []).includes("avatar.glb")) return;
      addCompareControl(slot, {url: `/api/avatars/${encodeURIComponent(a.avatar_id)}/artifacts/avatar.glb`,
        title: `${sexWord(a.sex)} avatar · ${a.height || "?"} cm · ${a.avatar_id}`});
    });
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
        if (!await appConfirm("Delete this avatar and its files?")) return;
        try { await api(`/api/avatars/${b.dataset.avDel}`, { method: "DELETE" }); }
        catch (e) { await appNotice(e.message); }
        refreshOutputs();
      }));

    // The permanent outputs history: every output ever made stays listed until it is
    // deleted. Each one opens in a popup window, downloads on its own, and its Delete
    // removes exactly that output. No ids are shown.
    const jobs = await api("/api/outputs");
    $("out-jobs").innerHTML = jobs.map((o, index) => {
      const when = o.created_at ? new Date(o.created_at).toLocaleString() : "";
      const size = o.size ? ` · ${(o.size / 1048576).toFixed(1)} MB` : "";
      const view = o.kind === "walk" ? `data-mp4="${o.url}" data-title="${o.label}"`
        : o.kind === "measurements" ? `data-json="${o.url}"`
        : `data-glb="${o.url}" data-title="${o.label}"`;
      const thumb = o.thumbnail_url
        ? `<img class="outfit-thumb-small" alt="" src="${o.thumbnail_url}">` : "";
      const delTarget = o.kind === "outfit" && o.outfit_id
        ? `data-outfit-del="${o.outfit_id}"`
        : `data-file-del="${o.job_id}|${o.file}"`;
      return `<div class="row output-row">
        ${thumb}
        <div class="output-text">
          <button class="link" ${view}>${o.label}</button>
          <div class="hint">${when}${size}${o.job_status ? ` · ${o.job_status}` : ""}</div>
        </div>
        <span data-compare-output-index="${index}"></span>
        <a class="link" href="${o.url}" download>Download</a>
        <button class="link danger" ${delTarget}>Delete</button>
      </div>`;
    }).join("") || '<p class="hint">no outputs yet — build an avatar, fit an outfit or build one from a photo</p>';
    const available = new Set(avatars.filter(a => (a.artifacts || []).includes("avatar.glb"))
      .map(a => `/api/avatars/${encodeURIComponent(a.avatar_id)}/artifacts/avatar.glb`));
    $("out-jobs").querySelectorAll("[data-compare-output-index]").forEach((slot) => {
      const output = jobs[Number(slot.dataset.compareOutputIndex)];
      if (!output || !["avatar", "fit", "outfit"].includes(output.kind) || !/\.glb$/i.test(output.file || "")) return;
      available.add(output.url);
      const when = output.created_at ? new Date(output.created_at).toLocaleString() : output.job_id;
      addCompareControl(slot, {url: output.url, title: `${output.label} · ${when}`});
    });
    for (const url of compareModels.keys()) if (!available.has(url)) compareModels.delete(url);
    updateCompareControls();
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
    $("out-jobs").querySelectorAll("[data-file-del]").forEach((b) =>
      b.addEventListener("click", async () => {
        const [jobId, name] = b.dataset.fileDel.split("|");
        if (!await appConfirm(`Delete ${name} from this run? This removes the file for good.`)) return;
        try {
          await api(`/api/jobs/${jobId}/artifacts/${name}`, { method: "DELETE" });
        } catch (e) { await appNotice(e.message); }
        refreshOutputs();
      }));
    $("out-jobs").querySelectorAll("[data-outfit-del]").forEach((b) =>
      b.addEventListener("click", async () => {
        if (!await appConfirm("Delete this outfit and its files?")) return;
        try { await api(`/api/gallery/${b.dataset.outfitDel}`, { method: "DELETE" }); }
        catch (e) { await appNotice(e.message); }
        refreshOutputs();
      }));
  } catch (e) { $("out-jobs").innerHTML = e.message; }
}

/* ---------------------------------------------------------------- boot */
// The 3D viewer is a CDN component. On a fully offline LAN it may not load — the popup
// says so when a 3D view is opened, and the Download link always works. It is not an
// alert: the bottom bar is for real job and start problems only.
renderAlert();
