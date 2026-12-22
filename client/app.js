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
document.querySelectorAll("nav button").forEach((b) => b.addEventListener("click", () => {
  document.querySelectorAll("nav button").forEach((x) => x.classList.remove("active"));
  document.querySelectorAll(".screen").forEach((x) => x.classList.remove("active"));
  b.classList.add("active");
  $(`screen-${b.dataset.screen}`).classList.add("active");
  if (b.dataset.screen === "jobs") refreshJobs();
  if (b.dataset.screen === "outputs") refreshOutputs();
  if (b.dataset.screen === "fit") refreshFitSelectors();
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
async function refreshFitSelectors() {
  try {
    const [avatars, gallery] = await Promise.all([api("/api/avatars"), api("/api/gallery")]);
    $("fit-avatar").innerHTML = avatars.map((a) =>
      `<option value="${a.avatar_id}">${a.avatar_id} — ${a.sex}, ${a.height} cm</option>`).join("");
    $("fit-outfit").innerHTML = gallery.map((o) =>
      `<option value="${o.outfit_id}">${o.name} (${o.category})</option>`).join("");
  } catch (e) { say("fit-result", `cannot list: ${e.message}`); }
}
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
      seconds: 60, video: $("fit-walk").checked,
    };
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
  walk_bake: "rendering the walk video",
  job: "finalising outputs",
};
const AGENT_STAGES = 3;
const TERMINAL = ["DONE", "NEEDS_REVIEW", "REFUSED", "BROKE"];
const jobState = {};   // job_id -> {started:Set, status, label}
const watchers = {};   // job_id -> EventSource
let lastJobs = [];

function progressOf(j) {
  const st = jobState[j.job_id];
  const status = TERMINAL.includes(j.status) ? j.status : (st && st.status) || j.status;
  if (status === "DONE") return [100, "done", ""];
  if (status === "NEEDS_REVIEW") return [100, "needs review", ""];
  if (status === "REFUSED" || status === "BROKE")
    return [st ? Math.max(12, (st.started.size / AGENT_STAGES) * 90) : 100,
            (st && st.label) || status.toLowerCase(), "fail"];
  if (st && st.started.size)
    return [Math.min(92, 6 + (st.started.size / AGENT_STAGES) * 86), st.label || "running", ""];
  return status === "RUNNING" ? [50, "running", ""] : [4, "queued", ""];
}

function renderJobList(jobs) {
  $("job-list").innerHTML = jobs.map((j) => {
    const [pct, label, cls] = progressOf(j);
    return `<li class="card" data-job="${j.job_id}"><b>${j.template}</b> — ${j.status}<br>
      <div class="bar ${cls}"><div class="fill" style="width:${pct}%"></div></div>
      <small class="stage">${label}</small><br><small>${j.job_id}</small></li>`;
  }).join("") || "<li>nothing yet</li>";
  $("job-list").querySelectorAll("[data-job]").forEach((el) =>
    el.addEventListener("click", () => showJob(el.dataset.job)));
}

function ingest(jobId, ev) {
  const st = jobState[jobId] || (jobState[jobId] = { started: new Set(), status: "QUEUED", label: "" });
  st.status = ev.status;
  const m = /stage (\S+) attempt (\d+)/.exec(ev.detail || "");
  if (m) {
    st.started.add(m[1]);
    st.label = (STAGE_LABEL[m[1]] || m[1]) + (Number(m[2]) > 1 ? ` — attempt ${m[2]}` : "");
  }
  if ($("screen-jobs").classList.contains("active")) renderJobList(lastJobs);
}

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
  } catch (e) { $("job-list").innerHTML = `<li>${e.message}</li>`; }
}
setInterval(() => { if ($("screen-jobs").classList.contains("active")) refreshJobs(); }, 5000);

async function showJob(jobId) {
  const j = await api(`/api/jobs/${jobId}`);
  const events = (j.events || []).map((e) =>
    `<tr><td>${e.status}</td><td>${e.detail || ""}</td></tr>`).join("");
  const files = (j.artifacts || []).map((f) =>
    `<li><a href="/api/jobs/${jobId}/artifacts/${f}">${f}</a></li>`).join("");
  $("job-detail").innerHTML = `<h3>${jobId} — ${j.status}</h3>
    <table><tr><th>status</th><th>detail</th></tr>${events}</table>
    <ul>${files}</ul>`;
}

/* ---------------------------------------------------------------- boot */
// The 3D viewer is a CDN component. On a fully offline LAN it may not load —
// fall back to plain downloads so nothing is ever a dead screen.
window.addEventListener("load", () => {
  setTimeout(() => {
    if (!customElements.get("model-viewer")) {
      const v = $("glb-viewer");
      if (v) v.outerHTML = '<p id="glb-viewer" class="hint">Interactive 3D preview needs ' +
        'the model-viewer script (first load with internet). Use the Download link below.</p>';
    }
  }, 2500);
});

/* ---------------------------------------------------------------- 10.2: outputs */
const showGlb = (url) => {
  $("mp4-player").style.display = "none";
  $("glb-viewer").style.display = "";
  $("glb-viewer").src = url;
  $("dl").href = url;
  $("dl").textContent = `Download ${url.split("/").pop()}`;
};
const showMp4 = (url) => {
  $("glb-viewer").style.display = "none";
  $("mp4-player").style.display = "";
  $("mp4-player").src = url;
  $("dl").href = url;
  $("dl").textContent = `Download ${url.split("/").pop()}`;
};

async function refreshOutputs() {
  try {
    // the created avatar (Output 1) leads the section — newest first
    const avatars = [...(await api("/api/avatars"))].reverse();
    $("out-avatars").innerHTML = avatars.map((a) => {
      const m = a.measurements || {};
      return `<div class="avatar-card">
        <img class="avatar-photo" alt="${a.avatar_id}"
             src="/api/avatars/${a.avatar_id}/avatar.jpg"
             onerror="this.onerror=null;this.src='/api/thumbs/${a.avatar_id}'">
        <div>
          <b>${a.avatar_id}</b>${a === avatars[0] ? ' <span class="badge">newest</span>' : ""}<br>
          <small>${a.sex || "?"} · ${a.age || "?"} yrs · ${a.height || "?"} cm ·
            chest ${m.chest ?? "?"} · waist ${m.waist ?? "?"} · hip ${m.hip ?? "?"}</small>
          <div>
            <button class="link" data-av-glb="/api/avatars/${a.avatar_id}/avatar.glb">View body (Output 1)</button>
            <button class="link" data-av-fit="${a.avatar_id}">Fit outfits on this avatar</button>
          </div>
        </div>
      </div>`;
    }).join("") || '<p class="hint">no avatar yet — build one on the Base or Video tab</p>';
    $("out-avatars").querySelectorAll("[data-av-glb]").forEach((b) =>
      b.addEventListener("click", () => showGlb(b.dataset.avGlb)));
    $("out-avatars").querySelectorAll("[data-av-fit]").forEach((b) =>
      b.addEventListener("click", () => {
        document.querySelector('[data-screen="fit"]').click();
        setTimeout(() => { const s = $("fit-avatar"); if (s) s.value = b.dataset.avFit; }, 300);
      }));

    const gallery = await api("/api/gallery?built=1");
    $("out-gallery").innerHTML = gallery.map((o) =>
      `<button class="link" data-glb="/api/gallery/${o.outfit_id}/artifacts/${o.preview}">
         ${o.name} — 3D outfit (Output 4)</button>`).join("") || "no built outfits yet";
    $("out-gallery").querySelectorAll("[data-glb]").forEach((b) =>
      b.addEventListener("click", () => showGlb(b.dataset.glb)));

    const jobs = await api("/api/jobs");
    const done = jobs.filter((j) => j.status === "DONE" || j.status === "NEEDS_REVIEW");
    const rows = [];
    for (const j of done) {
      for (const f of j.artifacts || []) {
        const url = `/api/jobs/${j.job_id}/artifacts/${f}`;
        if (f.endsWith(".glb")) rows.push(`<button class="link" data-glb="${url}">${j.job_id}/${f}</button>`);
        if (f.endsWith(".mp4")) rows.push(`<button class="link" data-mp4="${url}">${j.job_id}/${f} (Output 3)</button>`);
        if (f === "measurements.json") rows.push(
          `<button class="link" data-json="${url}">${j.job_id}/measurements.json</button>`);
      }
    }
    $("out-jobs").innerHTML = rows.join("") || "no artifacts yet";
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
  } catch (e) { $("out-jobs").innerHTML = e.message; }
}
