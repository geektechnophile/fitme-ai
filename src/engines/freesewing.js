/**
 * Engine 2 — FreeSewing, as the published designs.
 *
 * The sheet this engine hands the studio is drafted, every time it is asked, by the real
 * FreeSewing design for that garment class — `@freesewing/teagan` for a tee, `simon` for a
 * shirt, `bella` for a dress, `carlton` for a coat, `huey` for a hoodie, `sandy` for a skirt,
 * `titan` for trousers, `brian` for a body block, `aaron` for a tank. Nothing is
 * pre-generated: the design package is instantiated with *this body's* measurements and
 * *this garment's* fit, FreeSewing runs its own draft pipeline, and the geometry comes out
 * of FreeSewing's own renderer.
 *
 * The path is:
 *
 *   garment ─▶ fs-body.js        nine garment numbers ⇒ FreeSewing's 38 body measurements
 *           ─▶ design(options)   fit ratios ⇒ the design's own option vocabulary
 *           ─▶ pattern.draft()   FreeSewing's preDraft → draftPartForSet → postDraft
 *           ─▶ pattern.render()  FreeSewing's SVG, with its own layout, grainlines and notches
 *           ─▶ parse here        SVG groups ⇒ the atelier's panel model (point polygons)
 *
 * Parsing the renderer's own output — rather than reaching into `part.paths` — is
 * deliberate. It is the geometry FreeSewing actually *publishes* for these options: the
 * same paths it would print. The atelier then draws those polygons in its own ink instead
 * of FreeSewing's stylesheet, which is the only thing it changes.
 *
 * Loaded with a dynamic `import()` and one design package per garment class, so pressing
 * FreeSewing fetches core + one design, not nine.
 */

import { FS_BLOCKS, FS_LOADERS, clampToDesign, fsMeasureOverrides, fsMeasurements, fsOptions, pickMeasurements } from "./fs-body.js";
import {
  describeMeasurements,
  describePanels,
  inputFingerprint,
  panelFingerprint,
  startDetail,
  totalArea,
} from "./detail.js";

const r1 = (v) => Math.round(v * 10) / 10;

/* --------------------------------------------------------------- SVG reading */

const NUM = /-?\d*\.?\d+(?:e[-+]?\d+)?/gi;

/**
 * Flattens an SVG path `d` into the point polygon the sheet draws.
 * FreeSewing emits absolute `M`/`L`/`C`/`Q`/`Z`; relative forms are handled too so an
 * older renderer or a plugin path cannot break the sheet.
 */
export function flattenD(d, steps = 8) {
  const tokens = String(d).match(/[MmLlCcQqZzHhVv]|-?\d*\.?\d+(?:e[-+]?\d+)?/gi) || [];
  const pts = [];
  let i = 0;
  let cx = 0;
  let cy = 0;
  let cmd = "M";
  const num = () => Number(tokens[i++]);
  const push = (x, y) => pts.push([r1(x), r1(y)]);
  const curve = (x1, y1, x2, y2, x, y) => {
    for (let k = 1; k <= steps; k += 1) {
      const t = k / steps;
      const u = 1 - t;
      push(
        u * u * u * cx + 3 * u * u * t * x1 + 3 * u * t * t * x2 + t * t * t * x,
        u * u * u * cy + 3 * u * u * t * y1 + 3 * u * t * t * y2 + t * t * t * y
      );
    }
    cx = x;
    cy = y;
  };
  const quad = (x1, y1, x, y) => {
    for (let k = 1; k <= steps; k += 1) {
      const t = k / steps;
      const u = 1 - t;
      push(u * u * cx + 2 * u * t * x1 + t * t * x, u * u * cy + 2 * u * t * y1 + t * t * y);
    }
    cx = x;
    cy = y;
  };

  while (i < tokens.length) {
    if (/^[a-z]$/i.test(tokens[i])) cmd = tokens[i++];
    const rel = cmd === cmd.toLowerCase();
    const C = cmd.toUpperCase();
    if (C === "M") {
      const x = num();
      const y = num();
      cx = rel ? cx + x : x;
      cy = rel ? cy + y : y;
      push(cx, cy);
      cmd = rel ? "l" : "L";
    } else if (C === "L") {
      const x = num();
      const y = num();
      cx = rel ? cx + x : x;
      cy = rel ? cy + y : y;
      push(cx, cy);
    } else if (C === "H") {
      const x = num();
      cx = rel ? cx + x : x;
      push(cx, cy);
    } else if (C === "V") {
      const y = num();
      cy = rel ? cy + y : y;
      push(cx, cy);
    } else if (C === "C") {
      const x1 = num();
      const y1 = num();
      const x2 = num();
      const y2 = num();
      const x = num();
      const y = num();
      curve(rel ? cx + x1 : x1, rel ? cy + y1 : y1, rel ? cx + x2 : x2, rel ? cy + y2 : y2, rel ? cx + x : x, rel ? cy + y : y);
    } else if (C === "Q") {
      const x1 = num();
      const y1 = num();
      const x = num();
      const y = num();
      quad(rel ? cx + x1 : x1, rel ? cy + y1 : y1, rel ? cx + x : x, rel ? cy + y : y);
    } else if (C === "Z") {
      break;
    } else {
      i += 1; // unknown command: skip one token rather than spin
    }
  }

  // drop the closing duplicate and points too close together to matter at sheet scale
  const out = [];
  for (const p of pts) {
    const last = out[out.length - 1];
    if (!last || Math.hypot(p[0] - last[0], p[1] - last[1]) > 0.4) out.push(p);
  }
  if (out.length > 3) {
    const a = out[0];
    const b = out[out.length - 1];
    if (Math.hypot(a[0] - b[0], a[1] - b[1]) < 0.4) out.pop();
  }
  return out;
}

/** Reads `name="…"` as a whole attribute — `d="…"` must not match inside `id="…"`. */
const attr = (tag, name) => {
  const m = tag.match(new RegExp(`(?:^|\\s)${name}="([^"]*)"`));
  return m ? m[1] : null;
};

/** Splits FreeSewing's SVG into its stacks (one per drafted part), with absolute offsets. */
export function readStacks(svg) {
  const text = String(svg);
  // A stack group wraps a part group (`…#fs-stack-<part>-part-<part>…`); only the outer
  // one is a panel, and its block runs to its own `end of group` comment — not to the next
  // start marker, which would be its own child.
  const marks = [...text.matchAll(/<!-- Start of group #(fs-stack-[^\s]+) -->/g)].filter(
    (m) => !m[1].includes("-part-")
  );
  const stacks = [];

  marks.forEach((mark) => {
    const from = mark.index;
    const close = text.indexOf(`<!-- end of group #${mark[1]} -->`, from);
    const block = text.slice(from, close > 0 ? close : text.length);
    let dx = 0;
    let dy = 0;
    for (const g of block.match(/<g [^>]*>/g) || []) {
      const t = g.match(/translate\(\s*([-\d.]+)[ ,]+([-\d.]+)\s*\)/);
      if (t) {
        dx += Number(t[1]);
        dy += Number(t[2]);
      }
    }
    const fabrics = [];
    for (const p of block.match(/<path\b[^>]*>/g) || []) {
      if (attr(p, "class") === "fabric") {
        const d = attr(p, "d");
        if (d) fabrics.push(d);
      }
    }
    const notches = [];
    for (const u of block.match(/<use\b[^>]*#(?:b?notch)[^>]*>/g) || []) {
      const x = Number(attr(u, "x"));
      const y = Number(attr(u, "y"));
      if (Number.isFinite(x) && Number.isFinite(y)) notches.push([r1(x + dx), r1(y + dy), 90]);
    }
    stacks.push({
      id: mark[1],
      dx,
      dy,
      fabrics,
      notches,
      onFold: /cutonfold/i.test(block),
      grain: /grainlineFrom/i.test(block),
    });
  });

  return stacks;
}

/* ------------------------------------------------------------------- naming */

/** `simon.collarStand` → "COLLAR STAND"; `library.sleeve` → "SLEEVE"; `brian.back` → "BACK". */
export function labelFor(id) {
  const tail = id.includes(".") ? id.split(".").slice(1).join(" ") : id.replace(/^fs-stack-/, "");
  const words = String(tail || id)
    .replace(/^fs-stack-/, "")
    .replace(/[-_]+/g, " ")
    .replace(/([a-z0-9])([A-Z])/g, "$1 $2")
    .replace(/\s+/g, " ")
    .trim();
  return words.toUpperCase();
}

const CODE = (i) => {
  const letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
  return i < 26 ? letters[i] : `${letters[Math.floor(i / 26) - 1]}${letters[i % 26]}`;
};

/* -------------------------------------------------------------------- draft */

/** Which design packages this page has already fetched — so the log can say cold or warm. */
const LOADED = new Set();

async function loadDesign(slug) {
  const loader = FS_LOADERS[slug];
  if (!loader) throw new Error(`unknown FreeSewing design \`${slug}\``);
  const mod = await loader();
  const key = Object.keys(mod).find((k) => k[0] === k[0].toUpperCase() && typeof mod[k] === "function");
  if (!key) throw new Error(`@freesewing/${slug} exported no design`);
  return mod[key];
}

/**
 * Drafts one FreeSewing design for this garment and returns both its panels and the
 * numbers it was drafted from (so the sheet can print them, and the trace can prove it).
 */
async function draftDesign(slug, garment, body, block, detail) {
  const cold = !LOADED.has(slug);
  const Design = await loadDesign(slug);
  LOADED.add(slug);
  const version = Design.designConfig?.data?.version || Design.designConfig?.version || "4.x";
  detail.phase(
    `import ${slug}`,
    `${cold ? "cold" : "warm"} · @freesewing/${slug}@${version} — ${cold ? "fetched now (dynamic import)" : "already in memory from an earlier draft"}`,
    { cold, pkg: `@freesewing/${slug}`, version }
  );

  const probe = new Design({});
  const requested = fsOptions(slug, garment, body);
  const measurements = pickMeasurements(probe, { ...body, ...fsMeasureOverrides(block, garment, body) });
  const options = clampToDesign(probe, requested);
  const clamped = Object.keys(requested).filter((k) => requested[k] !== options[k]);
  detail.phase(
    `options ${slug}`,
    `${Object.keys(measurements).length} measurements in, ${Object.keys(options).length} options resolved${
      clamped.length ? ` · clamped: ${clamped.join(", ")}` : ""
    }`,
    { options, clamped }
  );

  const pattern = new Design({ measurements, options, units: "metric" });
  pattern.draft();

  const errors = (pattern.setStores?.[0]?.logs?.error) || [];
  const warns = (pattern.setStores?.[0]?.logs?.warn) || [];
  const parts = Object.keys(pattern.parts?.[0] || {}).length;
  detail.phase(
    `draft ${slug}`,
    `FreeSewing drafted ${parts} part${parts === 1 ? "" : "s"} · ${errors.length} error(s) · ${warns.length} warning(s)`,
    { parts, errors: errors.length, warnings: warns.length, firstError: errors[0] || null }
  );

  const svg = pattern.render();
  detail.phase(
    `render ${slug}`,
    `FreeSewing rendered ${String(svg).length} bytes of SVG · sheet ${Math.round(pattern.width)}×${Math.round(pattern.height)} cm`,
    { svgBytes: String(svg).length, width: Math.round(pattern.width), height: Math.round(pattern.height) }
  );

  const stacks = readStacks(svg).filter((s) => s.fabrics.length);

  const panels = [];
  for (const stack of stacks) {
    const label = labelFor(stack.id.replace(/^fs-stack-/, ""));
    stack.fabrics.forEach((d, k) => {
      const raw = flattenD(d);
      if (raw.length < 3) return;
      const pts = raw.map(([x, y]) => [r1(x + stack.dx), r1(y + stack.dy)]);
      panels.push({
        code: CODE(panels.length),
        name: stack.id.replace(/^fs-stack-/, "") + (stack.fabrics.length > 1 ? `-${k + 1}` : ""),
        label: stack.fabrics.length > 1 ? `${label} ${k + 1}` : label,
        count: stack.onFold ? 1 : block.mirrored === false ? 1 : 2,
        onFold: stack.onFold,
        pts,
        darts: [],
        marks: [],
        notches: stack.notches,
        saCm: garment.measurements.sa_cm,
      });
    });
  }

  const notches = panels.reduce((n, p) => n + p.notches.length, 0);
  detail.phase(
    `parse ${slug}`,
    `SVG → ${panels.length} panel${panels.length === 1 ? "" : "s"} · ${panels.reduce((n, p) => n + p.pts.length, 0)} points · ${notches} notch(es)`,
    { panels: panels.length, points: panels.reduce((n, p) => n + p.pts.length, 0), notches }
  );

  const config = pattern.getConfig();
  return {
    slug,
    name: Design.designConfig?.name || slug,
    version,
    measurements,
    options,
    panels,
    errors,
    notches: panels.reduce((n, p) => n + p.notches.length, 0),
    width: pattern.width,
    height: pattern.height,
    svgLength: String(svg).length,
    parts: stacks.length,
    config,
  };
}

/**
 * The engine entry point: a garment in, FreeSewing panels out.
 * @param {object} garment
 * @returns {Promise<{panels: Array, trace: string[], stats: object, meta: object}>}
 */
export async function draftFreesewing(garment) {
  const block = FS_BLOCKS[garment.kind];
  if (!block) throw new Error(`no FreeSewing block for kind \`${garment.kind}\``);

  const detail = startDetail("freesewing", garment);
  const body = fsMeasurements(garment.measurements);
  detail.phase(
    "body model",
    `${Object.keys(body).length} FreeSewing measurements derived from the garment's 9 numbers · ${describeMeasurements(garment.measurements)}`,
    { measurements: body }
  );

  const slugs = block.designs(garment.measurements);
  const drafted = [];
  const panels = [];
  const trace = [];
  const version = (await import("@freesewing/core")).version;

  for (const slug of slugs) {
    const run = await draftDesign(slug, garment, body, block, detail);
    const kept = run.panels.filter((p) => !(block.drop || []).some((re) => re.test(p.name)));
    kept.forEach((p) =>
      panels.push({ ...p, label: block.rename?.[p.label] || p.label, code: CODE(panels.length) })
    );
    drafted.push({ ...run, panels: kept });
  }

  if (!panels.length) {
    throw new Error(`FreeSewing drafted nothing for ${garment.kind} (${slugs.join(", ")})`);
  }

  trace.push(
    ...drafted.map(
      (d) =>
        `@freesewing/${d.slug} ${d.version} — “${d.name}” · drafted live for this body · ${d.parts} part${
          d.parts === 1 ? "" : "s"
        } · ${d.panels.length} panel${d.panels.length === 1 ? "" : "s"} · ${Math.round(d.width)}×${Math.round(
          d.height
        )} cm sheet`
    )
  );
  trace.push(`${block.note}.`);
  trace.push(
    `measurements · ${Object.entries(drafted[0].measurements)
      .map(([k, v]) => `${k} ${v}`)
      .join(" · ")} (cm)`
  );
  trace.push(
    `options · ${Object.entries(drafted[0].options)
      .map(([k, v]) => `${k} ${typeof v === "number" ? Math.round(v * 1000) / 10 + "%" : v}`)
      .join(" · ")}`
  );
  const errors = drafted.flatMap((d) => d.errors).slice(0, 3);
  if (errors.length) trace.push(`freesewing logged ${errors.length} issue(s): ${errors[0]}`);

  const record = detail.finish({
    inputHash: inputFingerprint(garment),
    fingerprint: panelFingerprint(panels),
    panelLines: describePanels(panels),
    designs: drafted.map((d) => ({
      slug: d.slug,
      name: d.name,
      version: d.version,
      parts: d.parts,
      svgBytes: d.svgLength,
      width: Math.round(d.width),
      height: Math.round(d.height),
    })),
    options: drafted[0].options,
    measurementsUsed: Object.keys(drafted[0].measurements).length,
    panels: panels.length,
    points: panels.reduce((n, p) => n + p.pts.length, 0),
    notches: panels.reduce((n, p) => n + p.notches.length, 0),
    area: totalArea(panels),
  });

  return {
    detail: record,
    panels,
    trace,
    stats: {
      engine: `FreeSewing ${version}`,
      version,
      design: drafted.map((d) => `@freesewing/${d.slug}@${d.version}`).join(" + "),
      designs: drafted.map((d) => ({ slug: d.slug, name: d.name, version: d.version })),
      parts: panels.length,
      points: panels.reduce((n, p) => n + p.pts.length, 0),
      darts: 0,
      notches: panels.reduce((n, p) => n + p.notches.length, 0),
      options: drafted[0].options,
      measurements: drafted[0].measurements,
    },
    meta: {
      /* what the sheet prints under the drawing */
      stamp: `drafted live · freesewing ${version} · ${drafted.map((d) => d.slug).join("+")}`,
      designs: drafted.map((d) => ({ slug: d.slug, name: d.name, version: d.version })),
    },
  };
}
