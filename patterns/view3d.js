/* fitme-ai · 3D preview popup ------------------------------------------------
   Draws the black-and-white mesh from GET /api/3d/<stem> on a 2D canvas:
   rotate → project → painter-sort → flat shade.  No WebGL, no dependencies, so
   it behaves the same in every browser (and inside the sandbox preview).
   ------------------------------------------------------------------------- */
(function () {
  "use strict";

  const $ = (sel) => document.querySelector(sel);
  const LIGHT = norm([0.44, 0.72, 0.53]);
  const VIEWS = {
    front: { yaw: 0, pitch: 0.12 },
    back: { yaw: Math.PI, pitch: 0.12 },
    left: { yaw: -Math.PI / 2, pitch: 0.10 },
    right: { yaw: Math.PI / 2, pitch: 0.10 },
    iso: { yaw: -0.62, pitch: 0.20 }
  };

  const S = {
    open: false, mesh: null, stem: null, label: "",
    yaw: VIEWS.iso.yaw, pitch: VIEWS.iso.pitch, zoom: 1,
    spin: true, drag: null, raf: 0, cache: {}, error: null, busy: false
  };

  function norm(v) {
    const m = Math.hypot(v[0], v[1], v[2]) || 1;
    return [v[0] / m, v[1] / m, v[2] / m];
  }

  function el(id) { return document.getElementById(id); }

  /* ---------------------------------------------------------------- data -- */
  async function load(stem) {
    if (S.cache[stem]) return S.cache[stem];
    const res = await fetch("/api/3d/" + encodeURIComponent(stem),
      { cache: "no-store" });
    if (!res.ok) throw new Error("HTTP " + res.status);
    const data = await res.json();
    if (!data.ok || !data.positions || !data.indices.length) {
      throw new Error(data.error || "empty mesh");
    }
    const pos = new Float32Array(data.positions.length * 3);
    data.positions.forEach((p, i) => {
      pos[i * 3] = p[0]; pos[i * 3 + 1] = p[1]; pos[i * 3 + 2] = p[2];
    });
    const mesh = {
      pos,
      idx: Uint32Array.from(data.indices.flat()),
      tris: data.indices.length,
      height: data.height_mm || 1,
      width: data.width_mm || 1,
      parts: data.parts || [],
      garment: data.garment || "",
      size: data.size || "",
      audience: data.audience || "",
      category: data.category || "",
      fabric: data.fabric || ""
    };
    S.cache[stem] = mesh;
    return mesh;
  }

  /* --------------------------------------------------------------- modal -- */
  function setMeta(text) { el("v3dMeta").textContent = text; }

  async function open(sheet) {
    if (!sheet) return;
    S.open = true;
    S.stem = sheet.stem;
    S.label = sheet.garment || sheet.title || sheet.stem;
    el("modal3d").classList.add("open");
    el("v3dTitle").textContent = (sheet.garment || "SHEET").toUpperCase() + " · 3D";
    el("v3dSub").textContent = [sheet.category && String(sheet.category).toUpperCase(),
      sheet.size, sheet.stem].filter(Boolean).join("  ·  ");
    S.error = null;
    setMeta("BUILDING MESH…");
    resize();
    start();
    try {
      S.mesh = await load(sheet.stem);
      S.zoom = 1;
      setMeta(`${S.mesh.tris} TRIANGLES · B/W FLAT SHADE`);
    } catch (err) {
      S.error = (err && err.message) || String(err);
      setMeta("3D UNAVAILABLE — " + S.error.toUpperCase());
    }
  }

  function close() {
    S.open = false;
    el("modal3d").classList.remove("open");
    stop();
  }

  function resize() {
    const cv = el("v3dCanvas");
    const box = cv.parentElement.getBoundingClientRect();
    const dpr = Math.min(window.devicePixelRatio || 1, 2);
    cv.width = Math.max(320, Math.round(box.width * dpr));
    cv.height = Math.max(320, Math.round(box.height * dpr));
    cv.style.width = box.width + "px";
    cv.style.height = box.height + "px";
    S.dpr = dpr;
  }

  function start() {
    if (S.raf) return;
    const tick = () => {
      if (!S.open) { S.raf = 0; return; }
      if (S.spin && !S.drag) S.yaw += 0.007;
      draw();
      S.raf = requestAnimationFrame(tick);
    };
    S.raf = requestAnimationFrame(tick);
  }

  function stop() {
    if (S.raf) cancelAnimationFrame(S.raf);
    S.raf = 0;
  }

  /* -------------------------------------------------------------- render -- */
  function draw() {
    const cv = el("v3dCanvas");
    const ctx = cv.getContext("2d");
    if (!ctx) return;                                // canvas unsupported
    const W = cv.width, H = cv.height;
    ctx.setTransform(1, 0, 0, 1, 0, 0);
    ctx.fillStyle = "#ffffff";
    ctx.fillRect(0, 0, W, H);

    if (S.error || !S.mesh) {
      ctx.fillStyle = "#8a8a8e";
      ctx.font = `600 ${13 * (S.dpr || 1)}px -apple-system, Helvetica, Arial`;
      ctx.textAlign = "center";
      ctx.fillText(S.error ? "NO 3D MESH FOR THIS SHEET" : "BUILDING…",
        W / 2, H / 2);
      return;
    }

    const m = S.mesh;
    const ca = Math.cos(S.yaw), sa = Math.sin(S.yaw);
    const cb = Math.cos(S.pitch), sb = Math.sin(S.pitch);
    const span = Math.max(m.height, m.width);
    const scale = (Math.min(W, H) * 0.84 / span) * S.zoom;
    const cx = W / 2, cy = H / 2;
    const pos = m.pos, idx = m.idx, n = m.tris;

    // rotate + project once
    const px = new Float32Array(pos.length / 3);
    const py = new Float32Array(pos.length / 3);
    const pz = new Float32Array(pos.length / 3);
    for (let i = 0, j = 0; i < pos.length; i += 3, j += 1) {
      const x = pos[i], y = pos[i + 1], z = pos[i + 2];
      const x1 = x * ca + z * sa;
      const z1 = -x * sa + z * ca;
      const y2 = y * cb - z1 * sb;
      const z2 = y * sb + z1 * cb;
      px[j] = cx + x1 * scale;
      py[j] = cy - y2 * scale;
      pz[j] = z2;
    }

    const order = [];
    const depth = new Float32Array(n);
    for (let t = 0; t < n; t += 1) {
      const a = idx[t * 3], b = idx[t * 3 + 1], c = idx[t * 3 + 2];
      depth[t] = (pz[a] + pz[b] + pz[c]) / 3;
      order.push(t);
    }
    order.sort((p, q) => depth[p] - depth[q]);

    const line = (0.7 * (S.dpr || 1)).toFixed(2);
    ctx.lineWidth = line;
    ctx.lineJoin = "round";

    for (let k = 0; k < n; k += 1) {
      const t = order[k];
      const a = idx[t * 3], b = idx[t * 3 + 1], c = idx[t * 3 + 2];
      // face normal in view space (px/py/pz share one uniform scale)
      const ax = px[b] - px[a], ay = -(py[b] - py[a]), az = pz[b] - pz[a];
      const bx = px[c] - px[a], by = -(py[c] - py[a]), bz = pz[c] - pz[a];
      const nx = ay * bz - az * by;
      const ny = az * bx - ax * bz;
      const nz = ax * by - ay * bx;
      const len = Math.hypot(nx, ny, nz) || 1;
      const lum = Math.abs((nx * LIGHT[0] + ny * LIGHT[1] + nz * LIGHT[2]) / len);
      const g = Math.max(48, Math.min(252,
        Math.round(70 + 182 * (0.18 + 0.82 * lum))));
      const hex = g.toString(16).padStart(2, "0");
      ctx.beginPath();
      ctx.moveTo(px[a], py[a]);
      ctx.lineTo(px[b], py[b]);
      ctx.lineTo(px[c], py[c]);
      ctx.closePath();
      ctx.fillStyle = "#" + hex + hex + hex;
      ctx.fill();
      ctx.strokeStyle = "rgba(28,28,30,0.13)";
      ctx.stroke();
    }

    // ground line + caption
    ctx.fillStyle = "#a1a1a6";
    ctx.font = `600 ${10 * (S.dpr || 1)}px ui-monospace, Menlo, monospace`;
    ctx.textAlign = "left";
    ctx.fillText("B/W FLAT SHADE · DRAG TO ORBIT · SCROLL TO ZOOM",
      14 * (S.dpr || 1), H - 13 * (S.dpr || 1));
  }

  /* ------------------------------------------------------------- controls -- */
  function setView(name) {
    const v = VIEWS[name] || VIEWS.iso;
    S.yaw = v.yaw;
    S.pitch = v.pitch;
    document.querySelectorAll("#v3dViews .seg-btn").forEach((b) =>
      b.classList.toggle("on", b.dataset.view === name));
  }

  function wire() {
    const modal = el("modal3d");
    if (!modal) return;
    el("v3dClose").addEventListener("click", close);
    modal.addEventListener("click", (e) => { if (e.target === modal) close(); });
    window.addEventListener("resize", () => { if (S.open) resize(); });

    document.querySelectorAll("#v3dViews .seg-btn").forEach((b) =>
      b.addEventListener("click", () => { setView(b.dataset.view); S.spin = false; syncSpin(); }));

    el("v3dSpin").addEventListener("click", () => { S.spin = !S.spin; syncSpin(); });

    el("v3dSave").addEventListener("click", () => {
      const cv = el("v3dCanvas");
      cv.toBlob((blob) => {
        if (!blob) return;
        const a = document.createElement("a");
        a.href = URL.createObjectURL(blob);
        a.download = (S.stem || "garment") + "_3d.png";
        document.body.appendChild(a);
        a.click();
        document.body.removeChild(a);
        setTimeout(() => URL.revokeObjectURL(a.href), 4000);
      }, "image/png");
    });

    const cv = el("v3dCanvas");
    cv.addEventListener("pointerdown", (e) => {
      S.drag = { x: e.clientX, y: e.clientY };
      cv.setPointerCapture(e.pointerId);
      cv.style.cursor = "grabbing";
    });
    cv.addEventListener("pointermove", (e) => {
      if (!S.drag) return;
      S.yaw += (e.clientX - S.drag.x) * 0.010;
      S.pitch = Math.max(-1.25, Math.min(1.25,
        S.pitch + (e.clientY - S.drag.y) * 0.008));
      S.drag = { x: e.clientX, y: e.clientY };
    });
    const done = (e) => {
      S.drag = null;
      cv.style.cursor = "grab";
      if (e && e.pointerId !== undefined && cv.hasPointerCapture(e.pointerId)) {
        cv.releasePointerCapture(e.pointerId);
      }
    };
    cv.addEventListener("pointerup", done);
    cv.addEventListener("pointercancel", done);
    cv.addEventListener("wheel", (e) => {
      e.preventDefault();
      S.zoom = Math.max(0.45, Math.min(3.2, S.zoom * (e.deltaY > 0 ? 0.92 : 1.08)));
    }, { passive: false });

    document.addEventListener("keydown", (e) => {
      if (!S.open) return;
      if (e.key === "Escape") close();
      else if (e.key === " ") { S.spin = !S.spin; syncSpin(); e.preventDefault(); }
    });
  }

  function syncSpin() {
    const b = el("v3dSpin");
    b.setAttribute("aria-pressed", S.spin ? "true" : "false");
    b.textContent = S.spin ? "Pause spin" : "Spin";
  }

  window.view3d = { open, close };
  if (document.readyState !== "loading") wire();
  else document.addEventListener("DOMContentLoaded", wire);
})();
