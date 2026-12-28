/* fitme-ai · front / back technical flats ---------------------------------
   Replaces the old 3D popup: the sheet's garment is shown as two 2D
   elevations — a flat front view and a flat back view — rendered server-side
   from the same measurements that drive the pattern blocks
   (GET /api/flat/<stem>?view=front|back).
   ------------------------------------------------------------------------- */
(function () {
  "use strict";

  const $ = (s) => document.querySelector(s);
  const el = (id) => document.getElementById(id);

  const S = {
    open: false, stem: null, sheet: null, mode: "both", zoom: 1,
    cache: {}, loaded: 0, error: null
  };

  /* ---------------------------------------------------------------- data -- */
  function url(stem, view, bust) {
    return "/api/flat/" + encodeURIComponent(stem) +
      "?view=" + view + (bust ? "&t=" + bust : "");
  }

  function setMeta(text) {
    const m = el("f2dMeta");
    if (m) m.textContent = text;
  }

  function applyMode() {
    const stage = el("f2dStage");
    if (!stage) return;
    stage.dataset.mode = S.mode;
    [...document.querySelectorAll("#f2dMode .seg-btn")].forEach((b) => {
      b.classList.toggle("on", b.dataset.mode === S.mode);
    });
  }

  function applyZoom() {
    document.querySelectorAll(".f2d-pane img").forEach((img) => {
      img.style.transform = "scale(" + S.zoom.toFixed(3) + ")";
    });
    const z = el("f2dZoomLabel");
    if (z) z.textContent = Math.round(S.zoom * 100) + "%";
  }

  function panes() {
    return ["front", "back"].map((v) => el("f2dImg-" + v)).filter(Boolean);
  }

  function setImages(bust) {
    panes().forEach((img) => {
      const view = img.dataset.view;
      img.classList.remove("ready");
      img.src = url(S.stem, view, bust);
    });
  }

  /* --------------------------------------------------------------- modal -- */
  function open(sheet) {
    if (!sheet) return;
    S.open = true;
    S.stem = sheet.stem;
    S.sheet = sheet;
    S.zoom = 1;
    S.loaded = 0;
    S.error = null;
    el("modal2d").classList.add("open");
    el("f2dTitle").textContent =
      (sheet.garment || "SHEET").toUpperCase() + " · FRONT / BACK";
    el("f2dSub").textContent = [
      sheet.category && String(sheet.category).toUpperCase(),
      sheet.size && ("SIZE " + sheet.size),
      sheet.fabric && String(sheet.fabric).toUpperCase(),
      sheet.stem
    ].filter(Boolean).join("  ·  ");
    setMeta("AGENT RUNNING · PARSE → ASSEMBLE → RENDER → QA…");
    applyMode();
    applyZoom();
    setImages(Date.now());
    loadAudit(sheet.stem);
  }

  function close() {
    S.open = false;
    el("modal2d").classList.remove("open");
  }

  /* the agent's QA run: score badge + audit drawer ------------------------ */
  function agentUrl(stem) {
    return "/api/agent/" + encodeURIComponent(stem);
  }

  async function loadAudit(stem) {
    const badge = el("f2dQa");
    if (badge) {
      badge.dataset.state = "run";
      badge.textContent = "QA RUNNING…";
    }
    try {
      const res = await fetch(agentUrl(stem) + "?t=" + Date.now());
      if (!res.ok) throw new Error("HTTP " + res.status);
      const data = await res.json();
      S.audit = data;
      paintBadge(data);
      S.loaded = Math.max(S.loaded, panes().length);
      setMeta(metaLine(data));
    } catch (err) {
      if (badge) {
        badge.dataset.state = "fail";
        badge.textContent = "QA UNAVAILABLE";
      }
    }
  }

  function paintBadge(data) {
    const badge = el("f2dQa");
    if (!badge) return;
    const complete = !!data.complete;
    const acc = Math.round((data.accuracy || 0) * 100);
    badge.dataset.state = complete ? "pass" : (data.pass ? "warn" : "fail");
    badge.textContent = "QA " + Math.round((data.score || 0) * 100) + "%  ·  " +
      "VERIFIED " + acc + "%  ·  " + (complete ? "COMPLETE" : "INCOMPLETE");
    const bad = (data.checks || data.items || [])
      .filter((c) => !c.ok).map((c) => "✗ " + c.id + " — " + c.detail);
    const unver = (data.verification || [])
      .filter((r) => !r.ok).map((r) => "✗ fact " + r.id + " — " + r.detail);
    badge.title = (bad.concat(unver).join("\n") ||
      "every manifest item and every stated fact verified against the drawing");
  }

  function verificationRows(data) {
    const rows = data.verification || [];
    if (!rows.length) return "";
    const bad = rows.filter((r) => !r.ok);
    const show = bad.concat(rows.filter((r) => r.ok).slice(0, 8));
    const head = '<li class="ver"><b>node 4b · facts verified</b><span>' +
      (data.verified ? (data.verified.passed + "/" + data.verified.total +
        " facts · " + Math.round((data.accuracy || 0) * 100) + "%") : "") +
      ((data.unverifiable || []).length
        ? " · " + data.unverifiable.length + " unverifiable" : "") +
      "</span></li>";
    return head + show.map((r) =>
      '<li class="' + (r.ok ? "ok" : "bad") + '"><b>' +
      (r.ok ? "✓" : "✗") + " " + r.id + "</b><span>" + r.detail +
      "</span></li>").join("");
  }

  function metaLine(data) {
    const sh = S.sheet || {};
    const pieces = Array.isArray(sh.pieces) ? sh.pieces.length : sh.piece_count;
    const rs = data.research || {};
    const research = rs.triggered
      ? "RESEARCHED " + ((rs.filled || []).length + (rs.details || []).length) +
        " FACTS · " + (rs.sources || []).length + " SOURCE" +
        ((rs.sources || []).length === 1 ? "" : "S") +
        (rs.cached ? " · CACHED" : "")
      : "";
    return [
      "AGENT FLAT · " + (data.layers || []).length + " LAYERS",
      pieces ? pieces + " PIECES" : "",
      "QA " + Math.round((data.score || 0) * 100) + "%",
      "VERIFIED " + Math.round((data.accuracy || 0) * 100) + "%",
      data.complete ? "COMPLETE" : "INCOMPLETE",
      data.retries ? data.retries + " RETRY" : "0 RETRY",
      research
    ].filter(Boolean).join("  ·  ");
  }

  function researchRows(data) {
    const rs = data.research || {};
    if (!rs.triggered) return "";
    const facts = (rs.filled || []).length;
    const details = (rs.details || []).length;
    const srcs = (rs.sources || []).map((s) =>
      '<a href="' + s.url + '" target="_blank" rel="noopener">' +
      (s.title || s.url) + "</a>").join(", ");
    return '<li class="res"><b>node 0 · web research</b><span>' +
      (rs.provider || "?") + (rs.cached ? " (cached)" : "") + " · " +
      (facts + details) + " fact(s) applied" +
      ((rs.reasons || []).length ? " · " + rs.reasons.join(", ") : "") +
      (srcs ? "<br>" + srcs : "") + "</span></li>";
  }

  function wireAudit() {
    const badge = el("f2dQa");
    if (badge) badge.addEventListener("click", openAudit);
    const x = el("f2dAuditClose");
    if (x) x.addEventListener("click", () =>
      el("f2dAudit").classList.remove("open"));
    const exp = el("f2dExport");
    if (exp) exp.addEventListener("click", (e) => {
      e.preventDefault();
      if (S.stem) window.open("/api/export/" + encodeURIComponent(S.stem), "_blank");
    });
  }

  async function openAudit() {
    if (!S.audit) return;
    const box = el("f2dAuditBody");
    if (!box) return;
    const rows = researchRows(S.audit) + verificationRows(S.audit) +
      (S.audit.checks || S.audit.items || []).map((c) =>
      '<li class="' + (c.ok ? "ok" : "bad") + '"><b>' +
      (c.ok ? "✓" : "✗") + " " + c.id + "</b><span>" + c.detail + "</span></li>"
    ).join("");
    box.innerHTML = "<ul>" + rows + "</ul>";
    el("f2dAudit").classList.add("open");
  }

  function onLoad(e) {
    const img = e.currentTarget;
    img.classList.add("ready");
    S.loaded += 1;
    if (S.loaded >= panes().length) {
      const sh = S.sheet || {};
      const pieces = Array.isArray(sh.pieces) ? sh.pieces.length : sh.piece_count;
      setMeta([
        "2D TECHNICAL FLAT · FRONT + BACK",
        pieces ? pieces + " PIECES ON SHEET" : ""
      ].filter(Boolean).join("  ·  "));
    }
  }

  function onError(e) {
    const img = e.currentTarget;
    img.classList.remove("ready");
    S.error = "FLATS UNAVAILABLE FOR THIS SHEET";
    setMeta(S.error);
  }

  async function saveSvg() {
    try {
      const view = S.mode === "back" ? "back" : "front";
      const res = await fetch(url(S.stem, view, Date.now()));
      if (!res.ok) throw new Error("HTTP " + res.status);
      const text = await res.text();
      const a = document.createElement("a");
      a.href = URL.createObjectURL(new Blob([text], { type: "image/svg+xml" }));
      a.download = S.stem + "_" + view + ".svg";
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 4000);
    } catch (err) {
      setMeta("SAVE FAILED — " + String(err.message || err).toUpperCase());
    }
  }

  /* --------------------------------------------------------------- wiring -- */
  function boot() {
    const modal = el("modal2d");
    if (!modal) return;
    el("f2dClose").addEventListener("click", close);
    modal.addEventListener("click", (e) => {
      if (e.target === modal) close();
    });
    panes().forEach((img) => {
      img.addEventListener("load", onLoad);
      img.addEventListener("error", onError);
      img.addEventListener("click", () => {
        S.zoom = S.zoom > 1 ? 1 : 1.8;
        applyZoom();
      });
    });
    el("f2dMode").addEventListener("click", (e) => {
      const b = e.target.closest(".seg-btn");
      if (!b) return;
      S.mode = b.dataset.mode;
      applyMode();
    });
    el("f2dZoomIn").addEventListener("click", () => {
      S.zoom = Math.min(3, S.zoom * 1.25);
      applyZoom();
    });
    el("f2dZoomOut").addEventListener("click", () => {
      S.zoom = Math.max(0.6, S.zoom / 1.25);
      applyZoom();
    });
    el("f2dSave").addEventListener("click", saveSvg);
    wireAudit();
    document.addEventListener("keydown", (e) => {
      if (!S.open) return;
      if (e.key === "Escape") { e.stopPropagation(); close(); }
      else if (e.key === "f") { S.mode = "front"; applyMode(); }
      else if (e.key === "b") { S.mode = "back"; applyMode(); }
      else if (e.key === "a") { S.mode = "both"; applyMode(); }
    }, true);
  }

  window.flat2d = { open: open, close: close, boot: boot };
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", boot);
  } else {
    boot();
  }
})();
