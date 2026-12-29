/**
 * The draft's own log.
 *
 * "Is it generating the pattern every time, or is it loading a drawing somebody made earlier?"
 * is a question you cannot answer by looking at the sheet — two drafts of the same garment look
 * identical either way. So every engine returns, besides its panels, a *detail record*: what it
 * had to do to produce them, how long each step took, which upstream package or file was read,
 * and a fingerprint of the finished geometry.
 *
 * `draftWith()` then logs that record line by line, and compares this draft's fingerprint and
 * input hash with the previous draft of the same garment:
 *
 *   · inputs changed, geometry changed  → the sheet was drafted (this is the interesting case)
 *   · inputs identical, geometry identical → a deterministic repeat of a real draft, not a cache
 *   · inputs changed, geometry identical → suspicious: an option is being clamped away, and the
 *     log says so instead of letting the page pretend it re-drafted
 *
 * Nothing here is part of the drawing: this module only measures. It is deliberately free of
 * imports so it can be used by both engines and by the tests.
 */

/* ------------------------------------------------------------------ hashing */

/** FNV-1a, 32-bit, over a string — small, stable, and enough to tell two drafts apart. */
function fnv1a(text) {
  let hash = 0x811c9dc5;
  for (let i = 0; i < text.length; i += 1) {
    hash ^= text.charCodeAt(i);
    hash = Math.imul(hash, 0x01000193) >>> 0;
  }
  return hash;
}

const hex = (n) => n.toString(16).padStart(8, "0");

/** Two independent rounds so a 8-hex fingerprint does not collide on near-identical drafts. */
export function shortHash(text) {
  const a = fnv1a(String(text));
  const b = fnv1a(`${String(text)}|salt`);
  return `${hex(a)}${hex(b)}`.slice(0, 8);
}

/** The number a tailor would recognise: total cut area in cm². */
export function totalArea(panels) {
  let sum = 0;
  for (const panel of panels) {
    let a = 0;
    const pts = panel.pts;
    for (let i = 0; i < pts.length; i += 1) {
      const [x1, y1] = pts[i];
      const [x2, y2] = pts[(i + 1) % pts.length];
      a += x1 * y2 - x2 * y1;
    }
    sum += Math.abs(a / 2) * (Number(panel.count) || 1);
  }
  return Math.round(sum);
}

/**
 * A fingerprint of the finished geometry: every panel, its code, cut count, fold flag and every
 * point to a tenth of a millimetre. Two drafts with the same fingerprint are the same cut.
 */
export function panelFingerprint(panels) {
  const body = panels
    .map(
      (p) =>
        `${p.code}:${p.label}:${p.count}:${p.onFold ? 1 : 0}:${p.pts.map(([x, y]) => `${x},${y}`).join(" ")}`
    )
    .join("|");
  return shortHash(body);
}

/** A fingerprint of what the engine was *asked* for: the garment and its numbers. */
export function inputFingerprint(garment) {
  const m = garment?.measurements || {};
  const body = [
    garment?.id,
    garment?.kind,
    garment?.layerId,
    ...Object.keys(m)
      .sort()
      .map((k) => `${k}=${m[k]}`),
  ].join("|");
  return shortHash(body);
}

/** `ease 6→14, length 64→74` — the numbers that moved between two drafts of one garment. */
export function diffMeasurements(before, after) {
  const a = before || {};
  const b = after || {};
  const keys = [...new Set([...Object.keys(a), ...Object.keys(b)])].filter((k) => a[k] !== b[k]);
  return keys.map((k) => `${k} ${a[k] ?? "—"}→${b[k] ?? "—"}`).join(", ");
}

/* ------------------------------------------------------------------- phases */

/**
 * A tiny stopwatch for one draft.
 * @param {string} engine
 * @param {object} garment
 */
export function startDetail(engine, garment) {
  const phases = [];
  const startedAt = Date.now();
  let mark = startedAt;
  return {
    engine,
    garmentId: garment?.id,
    kind: garment?.kind,
    phases,
    /** Records one step. `note` is the human sentence; `meta` rides into the log line. */
    phase(name, note, meta) {
      const at = Date.now();
      const ms = at - mark;
      mark = at;
      const row = { name, ms, note: note || "", ...(meta || {}) };
      phases.push(row);
      return row;
    },
    /** Stops the clock and returns the record the engine hands back to `draftWith`. */
    finish(extra = {}) {
      const elapsed = Date.now() - startedAt;
      return { engine, garmentId: garment?.id, kind: garment?.kind, elapsed, phases, ...extra };
    },
  };
}

/* ------------------------------------------------------------------ printing */

const fmt = (n) => (Number.isFinite(n) ? `${Math.round(n * 10) / 10}` : "—");

/** One line per panel: `A FRONT ×2 · 34 pts · 44×114 cm · 2 316 cm²`. */
export function describePanels(panels) {
  return panels.map((p) => {
    const xs = p.pts.map((q) => q[0]);
    const ys = p.pts.map((q) => q[1]);
    const w = Math.max(...xs) - Math.min(...xs);
    const h = Math.max(...ys) - Math.min(...ys);
    let area = 0;
    for (let i = 0; i < p.pts.length; i += 1) {
      const [x1, y1] = p.pts[i];
      const [x2, y2] = p.pts[(i + 1) % p.pts.length];
      area += x1 * y2 - x2 * y1;
    }
    return `${p.code} ${p.label} ×${p.count}${p.onFold ? " FOLD" : ""} · ${p.pts.length} pts · ${fmt(w)}×${fmt(h)} cm · ${Math.round(
      Math.abs(area / 2)
    )} cm²`;
  });
}

/** The measurements, in the order the sheet prints them, as a `k v` list. */
export function describeMeasurements(measurements, keys = null) {
  const m = measurements || {};
  const names = keys || ["bust_cm", "waist_cm", "hip_cm", "length_cm", "sleeve_cm", "shoulder_cm", "hem_cm", "ease_cm", "sa_cm"];
  return names.filter((k) => m[k] !== undefined).map((k) => `${k.replace(/_cm$/, "")} ${m[k]}`).join(" · ");
}
