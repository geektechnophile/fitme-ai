/* FitMe AI — the thin mobile client (Sprint 10).
   Screens: base, video capture, outfit photo, fit mode, jobs, outputs (10.1, 10.2).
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

/* ---------------------------------------------------------------- screens */
document.querySelectorAll("body > nav button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("body > nav button").forEach((x) => x.classList.remove("active"));
  document.querySelectorAll(".screen").forEach((x) => x.classList.remove("active"));
  b.classList.add("active");
  $(`screen-${b.dataset.screen}`).classList.add("active");
  if (b.dataset.screen === "jobs") refreshJobs();
  if (b.dataset.screen === "outputs") refreshOutputs();
  if (b.dataset.screen === "fit") refreshFitSelectors();
  if (b.dataset.screen === "assets") refreshAssets();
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

function follow(jobId, outId) {
  say(outId, `job ${jobId} started — watching events…`);
  const es = new EventSource(`/api/jobs/${jobId}/events`);
  es.onmessage = (e) => {
    const ev = JSON.parse(e.data);
    say(outId, `${ev.status}  ${ev.detail || ""}`);
    if (["DONE", "NEEDS_REVIEW", "REFUSED", "BROKE"].includes(ev.status)) {
      es.close();
      api(`/api/jobs/${jobId}`).then((j) => say(outId, `finished: ${j.status}`, {
        artifacts: j.artifacts, record: `/api/jobs/${jobId}`,
      }));
    }
  };
  es.onerror = () => es.close();
}

/* ---------------------------------------------------------------- 10.1: base */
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
    say("base-result", `avatar ${a.avatar_id} ready`, { artifacts: a.artifacts });
  } catch (e) { say("base-result", `could not build: ${e.message}`); }
});

/* ---------------------------------------------------------------- 10.1: video */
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
    follow(run.job_id, "video-result");
  } catch (e) { say("video-result", `could not start: ${e.message}`); }
});

/* ---------------------------------------------------------------- 10.1: outfit */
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
    follow(run.job_id, "outfit-result");
  } catch (e) { say("outfit-result", `could not start: ${e.message}`); }
});

/* ---------------------------------------------------------------- 10.1: fit */
/* Each selector loads on its own and always reports its state — a silent empty
   dropdown is never acceptable. `fitPreset` (from "Fit outfits on this avatar")
   selects the avatar once the list arrives. */
let fitPreset = null;
let fitGalleryCache = [];

let fitAvatarsCache = [];

function fitAvatarOptions(avatars) {
  fitAvatarsCache = avatars;
  const sel = $("fit-avatar");
  sel.innerHTML = avatars.map((a) =>
    `<option value="${a.avatar_id}">${a.avatar_id} — ${a.sex}, ${a.height} cm</option>`).join("")
    || '<option value="">no avatar yet — build one on the Base or Video tab</option>';
  $("fit-avatar-note").textContent = `${avatars.length} avatar(s)`;
  if (fitPreset) {
    if (avatars.some((a) => a.avatar_id === fitPreset)) sel.value = fitPreset;
    else $("fit-avatar-note").textContent += ` — ${fitPreset} is not in the list`;
    fitPreset = null;
  }
  suggestWalkType();
}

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
    const nm = avatar.avatar_id;
    $("fit-outfit-note").textContent =
      `${rows.length} of ${gallery.length} garments fit ${nm} (${avatar.sex}, age ${Math.round(Number(avatar.age) || 0)}) — the rest are hidden as not made for this avatar`;
  } else if (avatar) {
    $("fit-outfit-note").textContent =
      `showing every garment (${rows.length} of ${gallery.length}) — some are not made for ${avatar.sex}, age ${Math.round(Number(avatar.age) || 0)}`;
  } else {
    $("fit-outfit-note").textContent = `${rows.length} of ${gallery.length} outfits`;
  }
  showFitOutfitPreview();
}

/* The garment's own preview, the moment it is picked (owner, 24 Dec): its picture
   when one exists; otherwise its real colours at once, and the picture is drawn in
   the background and stays saved. */
let fitPreviewToken = 0;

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
      showGlb(`/api/gallery/${row.outfit_id}/artifacts/${row.preview}`));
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
}

/* Ramp walk assets in the Fit screen: a cached stage and a reusable walk type. */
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
    fitWalksCache = await api("/api/walks");
    $("fit-walk-type").innerHTML = '<option value="">Automatic — match this avatar\'s sex and age</option>'
      + fitWalksCache.map((w) =>
        `<option value="${w.type_id}">${w.name || w.type_id} — ${w.built ? "cached, reused" : "not built yet"}</option>`).join("");
    suggestWalkType();
  } catch (e) {
    $("fit-walk-type").innerHTML = '<option value="">Automatic</option>';
    $("fit-walk-type-note").textContent = `cannot load walk types: ${e.message}`;
  }
}

function suggestWalkType() {
  // When the avatar changes, preselect its matching walk category if it is already
  // built. Each category carries its own sex (null = unisex) and age range.
  const avatar = fitAvatarsCache.find((a) => a.avatar_id === $("fit-avatar").value);
  const sel = $("fit-walk-type");
  if (!avatar || !fitWalksCache.length) return;
  const age = Number(avatar.age || 30);
  const sex = String(avatar.sex || "female");
  const fits = (w) => (!w.sex || w.sex === sex)
    && age >= w.min_age && age <= w.max_age;
  const category = fitWalksCache.find(fits);
  const match = category && category.built ? category : null;
  if (match) {
    sel.value = match.type_id;
    $("fit-walk-type-note").textContent = `${match.name || match.type_id} is built — it will be reused`;
  } else {
    sel.value = "";
    $("fit-walk-type-note").textContent = category
      ? `${category.name || category.type_id} matches this avatar — it is created on first use, or build it in Assets → Ramp walks`
      : "no cached walk for this avatar yet — it is created on first use, or build one in Assets → Ramp walks";
  }
}
$("fit-filter").addEventListener("input", () => fitOutfitOptions(fitGalleryCache));
$("fit-outfit").addEventListener("change", () => showFitOutfitPreview());
$("fit-avatar").addEventListener("change", () => {
  suggestWalkType();
  fitOutfitOptions(fitGalleryCache);   // a new avatar means a new valid-garment list
});
$("fit-outfit-all").addEventListener("change", () => fitOutfitOptions(fitGalleryCache));
$("fit-mode").addEventListener("change", () => {
  $("fit-ease").style.display = $("fit-mode").value === "custom_tailored" ? "" : "none";
});

$("fit-start").addEventListener("click", async () => {
  const avatarId = $("fit-avatar").value;
  const outfitId = $("fit-outfit").value;
  if (!avatarId || !outfitId) return say("fit-result", "pick an avatar and an outfit");
  try {
    say("fit-result", "starting…");
    const [avatars, gallery] = await Promise.all([api("/api/avatars"), api("/api/gallery")]);
    const avatar = avatars.find((a) => a.avatar_id === avatarId);
    const outfit = gallery.find((o) => o.outfit_id === outfitId);
    const req = {
      workflow: "C", avatar: avatar.folder, mode: $("fit-mode").value,
      seconds: Number($("fit-seconds").value), video: $("fit-walk").checked,
      stage_id: $("fit-stage").value || "white_cyclorama",
    };
    if ($("fit-walk-type").value) req.walk_type = $("fit-walk-type").value;
    // The API may hand `spec` back already parsed — never assume a string.
    const spec = typeof outfit.spec === "string" ? JSON.parse(outfit.spec) : outfit.spec;
    if (spec) req.spec = spec;
    req.outfit = outfit.outfit_id;   // the agent fits by catalogue id when it exists
    req.variant = outfit.variant || ""; // there, and falls back to the spec otherwise
    req.name = outfit.name;
    if ($("fit-mode").value === "custom_tailored") {
      req.ease = { chest: Number($("ease-chest").value), waist: Number($("ease-waist").value) };
    }
    const run = await api("/api/agent/run", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify(req),
    });
    follow(run.job_id, "fit-result");
  } catch (e) { say("fit-result", `could not start: ${e.message}`); }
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
    catch (err) { alert(err.message); }
    return refreshJobs();
  }
  if (btn && btn.dataset.del !== undefined) {
    if (!confirm(`Delete ${id} and all its files?`)) return;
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
  } catch (e) { $("job-list").innerHTML = `<li>${e.message}</li>`; }
}
setInterval(() => { if ($("screen-jobs").classList.contains("active")) refreshJobs(); }, 5000);

/* The enterprise pipeline log (owner, 24 Dec): the five steps — avatar, outfit, fit,
   walk bake, walk render — each with its status, its processing time, every sub-step
   tagged created or used-cached, and every error. Built by the server from the
   agent's own records (GET /api/jobs/<id>/log); refreshes itself while the job runs. */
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

async function jobLogHtml(jobId) {
  const [log, j] = await Promise.all([api(`/api/jobs/${jobId}/log`), api(`/api/jobs/${jobId}`)]);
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
  const files = (j.artifacts || []).map((f) =>
    `<a class="jlog-file" href="/api/jobs/${jobId}/artifacts/${f}" download>${f}</a>`).join("");
  const raw = (j.events || []).map((e) =>
    `<div class="log-line">${e.at ?? ""}  ${e.status}  ${String(e.detail || "").replace(/</g, "&lt;")}</div>`).join("");
  return `<div class="jlog">
    <div class="jlog-top">
      <h3>Pipeline log — ${jobId}</h3>
      <div class="jlog-meta">
        <span class="pill ${log.status === "DONE" ? "ok" : TERMINAL.includes(log.status) && log.status !== "NEEDS_REVIEW" && log.status !== "CANCELLED" ? "fail" : log.status === "RUNNING" ? "run" : "pending"}">${log.status}</span>
        ${log.workflow ? `<span class="jlog-chip">workflow ${log.workflow}</span>` : `<span class="jlog-chip">${log.template || "job"}</span>`}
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
      lastLogHtml = html;
      $("job-detail").innerHTML = html;
    }
  } catch { /* keep the last log on screen */ }
}

/* ---------------------------------------------------------------- boot */
// The 3D viewer is a CDN component. On a fully offline LAN it may not load —
// say so plainly and lean on the Download link; never a silent dead button.
window.addEventListener("load", () => {
  setTimeout(() => {
    if (!customElements.get("model-viewer")) {
      const v = $("glb-viewer");
      if (v) v.style.display = "none";
      viewerNote("the interactive 3D preview needs the model-viewer script " +
        "(first load with internet). The Download link works regardless.");
    }
  }, 2500);
});

/* ---------------------------------------------------------------- 10.2: outputs */
const viewerNote = (msg) => { $("viewer-note").textContent = msg; };
const showGlb = (url) => {
  $("mp4-player").style.display = "none";
  $("dl").href = url;
  $("dl").textContent = `Download ${url.split("/").pop()}`;
  $("viewer").scrollIntoView({ behavior: "smooth", block: "nearest" });
  viewerNote("");
  if (!customElements.get("model-viewer")) {
    $("glb-viewer").style.display = "none";
    viewerNote("the interactive 3D preview needs the model-viewer script " +
      "(first load with internet). The Download link works regardless.");
    return;
  }
  const v = $("glb-viewer");
  v.style.display = "";
  v.setAttribute("src", url);   // the attribute — upgrades pick it up too
  v.addEventListener("error", () => {
    viewerNote(`could not load ${url.split("/").pop()} — the file is missing or damaged`);
  }, { once: true });
};
const showMp4 = (url) => {
  $("glb-viewer").style.display = "none";
  $("mp4-player").style.display = "";
  $("mp4-player").src = url;
  $("dl").href = url;
  $("dl").textContent = `Download ${url.split("/").pop()}`;
  $("viewer").scrollIntoView({ behavior: "smooth", block: "nearest" });
  viewerNote("");
};

/* The Assets tab has its OWN viewer (owner, 24 Dec): garments, stage pictures and
   walk pictures open right here — the Outputs viewer is only ever used for actual
   outputs, so browsing assets never hijacks the Outputs screen. */
function showAsset(kind, url, title) {
  $("assets-viewer").classList.remove("hidden");
  $("asset-viewer-title").textContent = title || "asset preview";
  const mv = $("asset-glb-viewer"), img = $("asset-img-viewer"), mp4 = $("asset-mp4-player");
  mv.style.display = "none"; img.style.display = "none"; mp4.style.display = "none";
  const note = (m) => { $("asset-viewer-note").textContent = m; };
  if (kind === "glb") {
    $("asset-dl").href = url;
    if (!customElements.get("model-viewer")) {
      note("the interactive 3D preview needs the model-viewer script " +
        "(first load with internet). The Download link works regardless.");
    } else {
      mv.style.display = "block";
      mv.setAttribute("src", url);
      if (title && /ramp walk/i.test(title)) {
        mv.setAttribute("autoplay", "");           // the walk plays itself
        mv.setAttribute("camera-controls", "");
        note("the ramp walk plays by itself — drag to turn the view, pinch or scroll to zoom");
      } else {
        mv.removeAttribute("autoplay");
        note("3D garment preview — drag to turn, pinch or scroll to zoom");
      }
    }
  } else if (kind === "mp4") {
    mp4.style.display = "block"; mp4.src = url; $("asset-dl").href = url;
    note("video preview");
  } else {
    img.style.display = "block"; img.src = url; $("asset-dl").href = url;
    note("picture preview");
  }
  $("assets-viewer").scrollIntoView({ behavior: "smooth", block: "nearest" });
}
$("asset-viewer-close").addEventListener("click", () =>
  $("assets-viewer").classList.add("hidden"));

async function refreshOutputs() {
  try {
    // the created avatar (Output 1) leads the section — newest first
    const avatars = [...(await api("/api/avatars"))].reverse();
    $("out-avatars").innerHTML = avatars.map((a) => {
      const m = a.measurements || {};
      // the builder writes no photo for base avatars — show a clean placeholder,
      // never a broken image; video/photo avatars carry thumbnail/avatar images
      const img = (a.artifacts || []).find((f) => /\.(jpe?g|png|webp)$/i.test(f));
      const photo = img
        ? `<img class="avatar-photo" alt="" src="/api/avatars/${a.avatar_id}/artifacts/${img}">`
        : `<div class="avatar-photo avatar-initials">${a.avatar_id.slice(0, 2).toUpperCase()}</div>`;
      return `<div class="avatar-card">
        ${photo}
        <div>
          <b>${a.avatar_id}</b>${a === avatars[0] ? ' <span class="badge">newest</span>' : ""}<br>
          <small>${a.sex || "?"} · ${a.age || "?"} yrs · ${a.height || "?"} cm${m.weight ? ` · ${m.weight} kg` : ""} ·
            chest ${m.chest ?? "?"} · waist ${m.waist ?? "?"} · hip ${m.hip ?? "?"}</small>
          <div class="row">
            <button class="link" data-av-glb="/api/avatars/${a.avatar_id}/artifacts/avatar.glb">View body (Output 1)</button>
            <button class="link" data-av-fit="${a.avatar_id}">Fit outfits on this avatar</button>
            <button class="link danger" data-av-del="${a.avatar_id}">Delete</button>
          </div>
        </div>
      </div>`;
    }).join("") || '<p class="hint">no avatar yet — build one on the Base or Video tab</p>';
    $("out-avatars").querySelectorAll("[data-av-glb]").forEach((b) =>
      b.addEventListener("click", () => showGlb(b.dataset.avGlb)));
    $("out-avatars").querySelectorAll("[data-av-fit]").forEach((b) =>
      b.addEventListener("click", () => {
        fitPreset = b.dataset.avFit;   // the select picks it up when the list lands
        document.querySelector('[data-screen="fit"]').click();
      }));
    $("out-avatars").querySelectorAll("[data-av-del]").forEach((b) =>
      b.addEventListener("click", async () => {
        if (!confirm(`Delete avatar ${b.dataset.avDel} and its files?`)) return;
        try { await api(`/api/avatars/${b.dataset.avDel}`, { method: "DELETE" }); }
        catch (e) { alert(e.message); }
        refreshOutputs();
      }));

    // (owner, 24 Dec) gallery assets live in the Assets tab only — the Outputs
    // tab shows nothing but actual outputs, each one its own card below
    const jobs = await api("/api/outputs");
    // The permanent outputs history (owner, 24 Dec): every output ever made stays
    // listed until it is deleted — no hundred-job cap, nothing replaced. Each card
    // opens in the viewer below without touching the list, downloads on its own,
    // and its Delete removes exactly that output.
    $("out-jobs").innerHTML = jobs.map((o) => {
      const when = o.created_at ? new Date(o.created_at).toLocaleString() : "";
      const size = o.size ? ` · ${(o.size / 1048576).toFixed(1)} MB` : "";
      const view = o.kind === "walk" ? `data-mp4="${o.url}"`
        : o.kind === "measurements" ? `data-json="${o.url}"`
        : `data-glb="${o.url}"`;
      const thumb = o.thumbnail_url
        ? `<img class="outfit-thumb-small" alt="" src="${o.thumbnail_url}">` : "";
      const delTarget = o.kind === "outfit" && o.outfit_id
        ? `data-outfit-del="${o.outfit_id}"`
        : `data-file-del="${o.job_id}|${o.file}"`;
      return `<div class="row output-row">
        ${thumb}
        <div class="output-text">
          <button class="link" ${view}>${o.label}</button>
          <div class="hint">${o.job_id}${when ? ` · ${when}` : ""}${size}${o.job_status ? ` · ${o.job_status}` : ""}</div>
        </div>
        <a class="link" href="${o.url}" download>Download</a>
        <button class="link danger" ${delTarget}>Delete</button>
      </div>`;
    }).join("") || '<p class="hint">no outputs yet — build an avatar, fit an outfit or build one from a photo</p>';
    $("out-jobs").querySelectorAll("[data-glb]").forEach((b) =>
      b.addEventListener("click", () => showGlb(b.dataset.glb)));
    $("out-jobs").querySelectorAll("[data-mp4]").forEach((b) =>
      b.addEventListener("click", () => showMp4(b.dataset.mp4)));
    $("out-jobs").querySelectorAll("[data-json]").forEach((b) =>
      b.addEventListener("click", async () => {
        const d = await api(b.dataset.json);
        say("base-result", "measurements", d);
        document.querySelector('[data-screen="base"]').click();
      }));
    $("out-jobs").querySelectorAll("[data-file-del]").forEach((b) =>
      b.addEventListener("click", async () => {
        const [jobId, name] = b.dataset.fileDel.split("|");
        if (!confirm(`Delete ${name} from ${jobId}? This removes the file for good.`)) return;
        try {
          await api(`/api/jobs/${jobId}/artifacts/${name}`, { method: "DELETE" });
        } catch (e) { alert(e.message); }
        refreshOutputs();
      }));
    $("out-jobs").querySelectorAll("[data-outfit-del]").forEach((b) =>
      b.addEventListener("click", async () => {
        if (!confirm(`Delete outfit ${b.dataset.outfitDel} and its files?`)) return;
        try { await api(`/api/gallery/${b.dataset.outfitDel}`, { method: "DELETE" }); }
        catch (e) { alert(e.message); }
        refreshOutputs();
      }));
  } catch (e) { $("out-jobs").innerHTML = e.message; }
}

/* ---------------------------------------------------------------- assets */
/* Outfits, ramp walk stages and reusable ramp walks. A stage or a walk type is built
   once and cached; every job that selects it reuses the cache instead of generating. */
document.querySelectorAll("#screen-assets .subtabs button").forEach((b) =>
  b.addEventListener("click", () => {
    document.querySelectorAll("#screen-assets .subtabs button").forEach((x) =>
      x.classList.remove("active"));
    b.classList.add("active");
    for (const name of ["outfits", "stages", "walks"]) {
      $(`assets-${name}`).hidden = b.dataset.subtab !== name;
    }
    refreshAssets();
  }));

async function refreshAssets() {
  try {
    const gallery = await api("/api/gallery?built=1");
    $("assets-outfit-list").innerHTML = gallery.map((o) =>
      `<div class="row">${o.thumbnail
          ? `<img class="outfit-thumb-small" alt="" src="/api/gallery/${o.outfit_id}/artifacts/${o.thumbnail}">` : ""}
        <button class="link" data-aglb="/api/gallery/${o.outfit_id}/artifacts/${o.preview}"
                data-atitle="${o.name}">${o.name} — ${o.category} · view in 3D</button></div>`).join("")
      || '<p class="hint">nothing built yet — use the Outfit tab</p>';
    $("assets-outfit-list").querySelectorAll("[data-aglb]").forEach((b) =>
      b.addEventListener("click", () => showAsset("glb", b.dataset.aglb, `${b.dataset.atitle} — 3D garment`)));
  } catch (e) { $("assets-outfit-list").innerHTML = e.message; }

  try {
    const stages = await api("/api/stages");
    $("assets-stage-list").innerHTML = stages.map((st) =>
      `<div class="row asset-row">
         ${st.preview ? `<img class="thumb zoomable" alt="click to enlarge" data-img="/api/stages/${st.stage_id}/artifacts/${st.preview}" data-title="${st.name} — stage picture" src="/api/stages/${st.stage_id}/artifacts/${st.preview}">`
                      : '<span class="thumb placeholder">no picture yet</span>'}
         <div><b>${st.name}</b>${st.default ? ' <span class="badge">default</span>' : ""}
           <div class="hint">cached ${st.builtin ? "out of the box" : new Date(st.created_at * 1000).toLocaleString()}</div>
           ${st.description ? `<details class="spec"><summary>the stage in detail</summary>
             <div class="hint spec-text">${st.description}</div></details>` : ""}
         </div>
       </div>`).join("");
    $("assets-stage-list").querySelectorAll("[data-img]").forEach((el) =>
      el.addEventListener("click", () => showAsset("img", el.dataset.img, el.dataset.title)));
  } catch (e) { $("assets-stage-list").innerHTML = e.message; }

  try {
    const walks = await api("/api/walks");
    $("assets-walk-list").innerHTML = walks.map((w) =>
      `<div class="row asset-row${w.reference ? " reference-row" : ""}">
         ${w.preview ? `<img class="thumb zoomable" alt="click to enlarge" data-img="/api/walks/${w.type_id}/artifacts/${w.preview}" data-title="${w.name || w.type_id} — walk picture" src="/api/walks/${w.type_id}/artifacts/${w.preview}">`
                     : '<span class="thumb placeholder">no picture yet</span>'}
         <div><b>${w.name || w.type_id}</b>
           ${w.reference ? '<span class="badge">replicated from your Dress.abc</span>' : ""}
           ${w.built ? '<span class="badge">built — cached, reused by jobs</span>'
                     : '<span class="badge dim">not built</span>'}
           <div class="hint">${w.type_id} · ${w.preset.replace(/_/g, " ")} · ages ${Math.floor(w.min_age)}–${Math.floor(w.max_age)}</div>
           ${w.reference ? '<div class="hint">the exact out-and-back ramp walk from your Dress.abc: 10.4 s, the 180° pivot turn and the walk back — generated and ready</div>' : ""}
           ${w.description ? `<details class="spec"><summary>the walk &amp; cloth behaviour</summary>
             <div class="hint spec-text">${w.description}</div></details>` : ""}
         </div>
         ${w.reference && w.built ? `<button class="link" data-watch-walk="/api/walks/${w.type_id}/artifacts/ramp_walk.glb" data-title="${w.name || w.type_id}">▶ Watch the walk (3D)</button>` : ""}
         ${w.built ? "" : `<button class="link" data-build-walk="${w.type_id}">Build &amp; cache</button>`}
       </div>`).join("");
    $("assets-walk-list").querySelectorAll("[data-watch-walk]").forEach((b) =>
      b.addEventListener("click", () =>
        showAsset("glb", b.dataset.watchWalk, `${b.dataset.title} — ramp walk`)));
    $("assets-walk-list").querySelectorAll("[data-build-walk]").forEach((b) =>
      b.addEventListener("click", async () => {
        say("walk-build-result", `building ${b.dataset.buildWalk}…`);
        try {
          await api(`/api/walks/${b.dataset.buildWalk}/build`, { method: "POST" });
          say("walk-build-result", `${b.dataset.buildWalk} is built and cached — every job can now reuse it`);
          refreshAssets();
        } catch (e) { say("walk-build-result", `could not build: ${e.message}`); }
      }));
    $("assets-walk-list").querySelectorAll("[data-img]").forEach((el) =>
      el.addEventListener("click", () => showAsset("img", el.dataset.img, el.dataset.title)));
  } catch (e) { $("assets-walk-list").innerHTML = e.message; }
}

$("stage-create").addEventListener("click", async () => {
  const name = $("stage-name").value.trim();
  if (!name) return say("stage-result", "give the stage a name");
  try {
    const st = await api("/api/stages", {
      method: "POST", headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ name, description: $("stage-desc").value.trim() }),
    });
    say("stage-result", `stage "${st.name}" is created and cached — it can now be selected in the Fit tab`);
    $("stage-name").value = ""; $("stage-desc").value = "";
    refreshAssets();
  } catch (e) { say("stage-result", `could not create: ${e.message}`); }
});
