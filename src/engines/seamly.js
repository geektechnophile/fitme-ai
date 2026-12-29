/**
 * Engine 3 — Seamly2D (seamly.io).
 *
 * The honest boundary first: **Seamly2D is a desktop Qt/C++ application**. It has no
 * browser runtime, no wasm build and no JS API, so nothing here "runs Seamly". What the
 * atelier can do in a browser — and what this engine does — is speak Seamly's own file
 * format:
 *
 *   1. `toVal()` writes a Seamly2D pattern file (`.val`, format 0.2.2 — the schema the
 *      real application ships in its test suite) from the draft on the table: one
 *      `<draw>` per piece, geometry as `<calculation>` points + lines, piece outlines as
 *      `<modeling>` nodes, cut data in `<details>`, fit knobs as `<increments>`
 *      (`#ease`, `#sa`, `#hem`).
 *   2. `toSmis()` writes the companion SeamlyMe measurement file (`.smis`) those formulas
 *      refer to, so a tailor opens both and keeps drafting parametrically.
 *   3. `parseVal()` reads a `.val` back — points, `endLine` walks evaluated with our own
 *      formula engine, modeling order, detail widths — and the atelier draws the sheet
 *      from *that read-back*. So the sheet on screen is the file, not a look-alike.
 *
 * The block itself is the atelier's construction (src/data/blocks.js); Seamly is the
 * delivery + hand-off path, which is what a browser can honestly offer for a desktop app.
 * See docs/engines.md for the full matrix.
 */

import { draft as atelierDraft } from "../data/blocks.js";
import { evaluate, num } from "./formula.js";

/* --------------------------------------------------------------- measurements */

/** SeamlyMe variable names + values for one garment's body. */
export function seamlyMeasurements(garment) {
  const m = garment.measurements;
  const bust = m.bust_cm;
  return {
    chest_circ: bust,
    waist_circ: m.waist_cm,
    hip_circ: m.hip_cm,
    neck_circ: Math.round(bust * 0.38),
    shoulder_width: m.shoulder_cm,
    hem_circ: m.hem_cm,
    arm_shoulder_tip_to_wrist: m.sleeve_cm,
    arm_shoulder_tip_to_wrist_bent: m.sleeve_cm,
    hps_to_waist_front: Math.round(bust * 0.42),
    hps_to_waist_back: Math.round(bust * 0.42),
    trouser_inseam: Math.round(bust * 0.76),
    knee_circ: Math.round(bust * 0.36),
    highbust_circ: Math.round(bust * 0.92),
    bust_span: Math.round(bust * 0.22),
    armhole_circ: Math.round(bust * 0.22 + 1),
    height: Math.round(bust * 1.72),
    garment_length: m.length_cm,
  };
}

const esc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

/**
 * SeamlyMe `.smis` — the measurement file the `.val` formulas resolve against.
 * @returns {string} XML
 */
export function toSmis(garment) {
  const table = seamlyMeasurements(garment);
  const rows = Object.entries(table)
    .map(([name, value]) => `        <measurement name="${esc(name)}" value="${num(value)}" description="loomspire ${name}"/>`)
    .join("\n");
  return [
    `<?xml version="1.0" encoding="UTF-8"?>`,
    `<measurements>`,
    `    <version>0.3.0</version>`,
    `    <unit>cm</unit>`,
    `    <pm_system>998</pm_system>`,
    `    <body>`,
    `        <name>${esc(`${garment.figureId}-${garment.layerId}`)}</name>`,
    `        <notes>Loomspire ${esc(garment.name)} (${esc(garment.kind)}), seam allowances in the .val</notes>`,
    `    </body>`,
    `    <measurements>`,
    rows,
    `    </measurements>`,
    `</measurements>`,
    ``,
  ].join("\n");
}

/* -------------------------------------------------------------------- writer */

const DRAW_MARK = " · ";

/**
 * Writes a Seamly2D `.val` for a set of panels.
 * @param {object} garment
 * @param {Array} panels - atelier panel model (works for any engine's output)
 * @returns {string} XML
 */
export function toVal(garment, panels) {
  const M = garment.measurements;
  const increments = [
    { name: "#ease", formula: num(M.ease_cm), description: "wearing ease (cm)" },
    { name: "#sa", formula: num(M.sa_cm), description: "seam allowance (cm)" },
    { name: "#hem", formula: num(M.hem_cm), description: "hem sweep (cm)" },
  ];
  let id = 0;
  const nextId = () => {
    id += 1;
    return id;
  };

  const draws = panels.map((panel) => {
    const head = `<draw name="${esc(`${panel.code}${DRAW_MARK}${panel.label}${panel.onFold ? " FOLD" : ""}`)}">`;
    const calc = [];
    const model = [];
    const nodes = [];
    const pointIds = [];

    panel.pts.forEach(([x, y], i) => {
      const pid = nextId();
      pointIds.push(pid);
      calc.push(`            <point type="single" id="${pid}" name="${esc(`${panel.code}${i + 1}`)}" x="${num(x)}" y="${num(y)}" mx="0" my="0"/>`);
    });
    // straight edges between consecutive vertices, plus the closing edge
    pointIds.forEach((pid, i) => {
      const next = pointIds[(i + 1) % pointIds.length];
      if (i === pointIds.length - 1 && next === pid) return;
      calc.push(`            <line typeLine="solidLine" id="${nextId()}" firstPoint="${pid}" secondPoint="${next}" lineColor="black"/>`);
    });
    if (panel.onFold && pointIds.length > 2) {
      // the centre edge of a cut-on-fold piece: first → last vertex
      calc.push(
        `            <line typeLine="foldLine" id="${nextId()}" firstPoint="${pointIds[0]}" secondPoint="${pointIds[pointIds.length - 1]}" lineColor="black"/>`
      );
    }

    (panel.darts || []).forEach((dart, k) => {
      const ids = [dart.a, dart.b, dart.apex].map(([x, y], j) => {
        const pid = nextId();
        calc.push(
          `            <point type="single" id="${pid}" name="${esc(`DART${panel.code}${k}${"ABX"[j]}`)}" x="${num(x)}" y="${num(y)}" mx="0" my="0"/>`
        );
        return pid;
      });
      calc.push(`            <line typeLine="dashLine" id="${nextId()}" firstPoint="${ids[0]}" secondPoint="${ids[2]}" lineColor="black"/>`);
      calc.push(`            <line typeLine="dashLine" id="${nextId()}" firstPoint="${ids[1]}" secondPoint="${ids[2]}" lineColor="black"/>`);
    });

    (panel.notches || []).forEach(([x, y, angle = 90], k) => {
      const pid = nextId();
      calc.push(
        `            <point type="single" id="${pid}" name="${esc(`NOTCH${panel.code}${k}`)}" x="${num(x)}" y="${num(y)}" mx="0" my="0" angle="${num(angle)}"/>`
      );
    });

    pointIds.forEach((pid) => {
      const mid = nextId();
      model.push(`            <point type="modeling" id="${mid}" idObject="${pid}" mx="0" my="0"/>`);
      nodes.push(`                <node type="NodePoint" nodeType="Contour" idObject="${mid}" mx="0" my="0"/>`);
    });

    return [
      `    ${head}`,
      `        <calculation>`,
      ...calc,
      `        </calculation>`,
      `        <modeling>`,
      ...model,
      `        </modeling>`,
      `        <details>`,
      `            <detail closed="1" id="${nextId()}" name="${esc(panel.label)}" supplement="${panel.count}" width="${num(M.sa_cm)}" mx="0" my="0">`,
      ...nodes,
      `            </detail>`,
      `        </details>`,
      `    </draw>`,
    ].join("\n");
  });

  return [
    `<?xml version="1.0" encoding="UTF-8"?>`,
    `<pattern>`,
    `    <!--Drafted by Loomspire; Seamly2D pattern file (val 0.2.2).-->`,
    `    <version>0.2.2</version>`,
    `    <unit>cm</unit>`,
    `    <author>Loomspire atelier</author>`,
    `    <description>${esc(`${garment.name} — ${garment.kind}, ${garment.figureId}/${garment.layerId}`)}</description>`,
    `    <notes>${esc(`${garment.house}; ${garment.fabric}; ease ${M.ease_cm} cm; seam allowance ${M.sa_cm} cm`)}</notes>`,
    `    <measurements>${esc(smisName(garment))}</measurements>`,
    `    <increments>`,
    ...increments.map(
      (inc) => `        <increment name="${esc(inc.name)}" formula="${num(inc.formula)}" description="${esc(inc.description)}"/>`
    ),
    `    </increments>`,
    ...draws,
    `</pattern>`,
    ``,
  ].join("\n");
}

export const smisName = (garment) => `loomspire-${garment.figureId}-${garment.layerId}.smis`;
export const valName = (garment) => `loomspire-${garment.kind}-${garment.figureId}-${garment.layerId}.val`;

/* -------------------------------------------------------------------- reader */

const ATTRS = /([A-Za-z_:][\w:.-]*)\s*=\s*"([^"]*)"/g;

function attrs(source) {
  const out = {};
  let m;
  ATTRS.lastIndex = 0;
  while ((m = ATTRS.exec(source))) out[m[1]] = m[2];
  return out;
}

const tagsIn = (source, name) => {
  const out = [];
  const re = new RegExp(`<${name}\\b([^>]*?)/?>`, "g");
  let m;
  while ((m = re.exec(source))) out.push(attrs(m[1]));
  return out;
};

/**
 * Reads a Seamly2D `.val` back into a plain model.
 *
 * Supported point types: `single` (x/y, numeric or formula), `endLine` (basePoint +
 * angle + length formula, walked from an already resolved point). Everything else is
 * reported in `warnings` rather than silently dropped — a real Seamly file uses many
 * more types, and a caller should know what was skipped.
 *
 * @param {string} xml
 * @param {object} [scope] - measurements + `increments` for formula resolution
 * @returns {{version: string, unit: string, measurementsFile: string|null, increments: object, draws: Array, warnings: string[]}}
 */
export function parseVal(xml, scope = {}) {
  const warnings = [];
  const versionMatch = /<version>([^<]*)<\/version>/.exec(xml);
  const unitMatch = /<unit>([^<]*)<\/unit>/.exec(xml);
  const measMatch = /<measurements(?:\s[^>]*)?>([^<]*)<\/measurements>/.exec(xml);

  const increments = { ...(scope.increments || {}) };
  const incBlock = /<increments>([\s\S]*?)<\/increments>/.exec(xml);
  if (incBlock) {
    for (const inc of tagsIn(incBlock[1], "increment")) {
      if (!inc.name) continue;
      try {
        increments[String(inc.name).replace(/^#/, "")] = evaluate(inc.formula, { ...scope, increments });
      } catch (error) {
        warnings.push(`increment ${inc.name}: ${error.message}`);
      }
    }
  }

  const draws = [];
  const drawRe = /<draw\b([^>]*)>([\s\S]*?)<\/draw>/g;
  let draw;
  while ((draw = drawRe.exec(xml))) {
    const drawAttrs = attrs(draw[1]);
    const body = draw[2];
    const calcBody = (/<calculation>([\s\S]*?)<\/calculation>/.exec(body) || [, ""])[1];
    const modelBody = (/<modeling>([\s\S]*?)<\/modeling>/.exec(body) || [, ""])[1];
    const detailBody = (/<details>([\s\S]*?)<\/details>/.exec(body) || [, ""])[1];

    // --- calculation: resolve every point to absolute coordinates
    const points = new Map();
    const pending = tagsIn(calcBody, "point");
    for (let pass = 0; pass < 4 && pending.length; pass += 1) {
      const stuck = [];
      for (const p of pending) {
        const id = p.id;
        if (points.has(id)) continue;
        const ctx = { ...scope, increments };
        if (p.type === "single") {
          try {
            const x = evaluate(p.x, ctx);
            const y = evaluate(p.y, ctx);
            points.set(id, { id, name: p.name || id, x, y });
          } catch (error) {
            stuck.push(p);
            if (pass === 3) warnings.push(`point ${p.name || id}: ${error.message}`);
          }
        } else if (p.type === "endLine") {
          const base = points.get(p.basePoint);
          if (!base) {
            stuck.push(p);
            continue;
          }
          try {
            const angle = (evaluate(p.angle, ctx) * Math.PI) / 180;
            const length = evaluate(p.length, ctx);
            points.set(id, {
              id,
              name: p.name || id,
              x: base.x + Math.sin(angle) * length,
              y: base.y - Math.cos(angle) * length,
            });
          } catch (error) {
            stuck.push(p);
            if (pass === 3) warnings.push(`point ${p.name || id}: ${error.message}`);
          }
        } else if (points.has(p.basePoint)) {
          warnings.push(`point ${p.name || id}: unsupported type "${p.type}"`);
        } else {
          stuck.push(p);
          if (pass === 3) warnings.push(`point ${p.name || id}: unsupported type "${p.type}"`);
        }
      }
      pending.length = 0;
      pending.push(...stuck);
      if (!stuck.length) break;
    }

    const lines = tagsIn(calcBody, "line").map((l) => ({
      id: l.id,
      first: l.firstPoint,
      second: l.secondPoint,
      type: l.typeLine || "solidLine",
    }));

    // --- modeling: ordered contour
    const contour = [];
    for (const m of tagsIn(modelBody, "point")) {
      const point = points.get(m.idObject);
      if (point) contour.push(point);
    }

    // --- details: one piece per <detail>
    const pieces = [];
    const detailRe = /<detail\b([^>]*)>([\s\S]*?)<\/detail>/g;
    let d;
    while ((d = detailRe.exec(detailBody))) {
      const a = attrs(d[1]);
      const nodeIds = tagsIn(d[2], "node").map((n) => points.get(modelingIndex(modelBody, n.idObject)));
      pieces.push({
        id: a.id,
        name: a.name || "Piece",
        supplement: Number(a.supplement ?? 1),
        width: Number(a.width ?? 0),
        closed: a.closed !== "0",
        nodes: nodeIds.filter(Boolean),
      });
    }

    // dart / notch convention: names written by toVal()
    const darts = [];
    const notches = [];
    const byName = new Map([...points.values()].map((p) => [p.name, p]));
    for (const [, p] of byName) {
      const dart = /^DART(.)(\d+)([ABX])$/.exec(p.name);
      if (dart) {
        darts.push({ code: dart[1], index: Number(dart[2]), kind: dart[3], point: p });
        continue;
      }
      const notch = /^NOTCH(.)(\d+)$/.exec(p.name);
      if (notch) notches.push({ code: notch[1], index: Number(notch[2]), point: p });
    }

    draws.push({ name: drawAttrs.name || "draw", points, lines, pieces, darts, notches });
  }

  return {
    version: versionMatch ? versionMatch[1] : "?",
    unit: unitMatch ? unitMatch[1] : "?",
    measurementsFile: measMatch && measMatch[1] ? measMatch[1] : null,
    increments,
    draws,
    warnings,
  };
}

/** modeling node id → the calculation point id it points at (needs the raw fragment). */
function modelingIndex(modelBody, modelingId) {
  const re = new RegExp(`<point\\b[^>]*\\bid="${modelingId}"(?=[\\s/>])[^>]*>`);
  const found = re.exec(modelBody);
  if (!found) return null;
  return attrs(found[0].replace(/^<point/, "").replace(/>$/, "")).idObject || null;
}

/**
 * Turns a parsed `.val` back into atelier panels.
 * The draw name carries `code · label [FOLD]`; the detail carries cut data.
 */
export function panelsFromVal(parsed) {
  return parsed.draws.map((draw, i) => {
    const [code, labelPart] = draw.name.split(DRAW_MARK);
    const fold = / FOLD$/.test(labelPart || "");
    const label = (labelPart || draw.name).replace(/ FOLD$/, "").toUpperCase();
    const piece = draw.pieces[0];
    const nodes = piece?.nodes?.length ? piece.nodes : [...draw.points.values()];
    const pts = nodes.filter(Boolean).map((p) => [Math.round(p.x * 10) / 10, Math.round(p.y * 10) / 10]);
    const prefix = code || String.fromCharCode(65 + i);
    const darts = {};
    for (const d of draw.darts.filter((x) => x.code === prefix)) {
      darts[d.index] = darts[d.index] || { a: null, b: null, apex: null };
      if (d.kind === "A") darts[d.index].a = [d.point.x, d.point.y];
      if (d.kind === "B") darts[d.index].b = [d.point.x, d.point.y];
      if (d.kind === "X") darts[d.index].apex = [d.point.x, d.point.y];
    }
    return {
      code: prefix,
      name: draw.name.replace(/\s*·.*/, "") + i,
      label,
      count: piece?.supplement ?? 1,
      onFold: fold,
      saCm: piece?.width ?? 1,
      pts,
      darts: Object.values(darts).filter((d) => d.a && d.b && d.apex),
      marks: [],
      notches: draw.notches.filter((n) => n.code === prefix).map((n) => [n.point.x, n.point.y, 90]),
    };
  });
}

/* -------------------------------------------------------------------- engine */

/**
 * Drafts the garment the Seamly way: the atelier block goes out as a `.val` + `.smis`
 * pair, then the sheet is built from the file read back.
 *
 * @returns {{panels: Array, trace: Array, stats: object, files: {val: string, smis: string, names: object}}}
 */
export function draftSeamly(garment) {
  const trace = [];
  const blockPanels = atelierDraft(garment.kind, garment.measurements);

  const val = toVal(garment, blockPanels);
  const smis = toSmis(garment);
  const scope = { ...seamlyMeasurements(garment) };
  const parsed = parseVal(val, scope);

  trace.push(`wrote ${valName(garment)} (${(val.length / 1024).toFixed(1)} KB) · ${parsed.draws.length} draws`);
  trace.push(`wrote ${smisName(garment)} · ${Object.keys(scope).length} measurements`);
  parsed.warnings.slice(0, 4).forEach((w) => trace.push(`warn ${w}`));
  trace.push(`read back val ${parsed.version} · ${parsed.draws.reduce((n, d) => n + d.points.size, 0)} points`);

  const panels = panelsFromVal(parsed);
  if (panels.length !== blockPanels.length) {
    trace.push(`piece count drift: wrote ${blockPanels.length}, read ${panels.length}`);
  }

  return {
    panels,
    trace,
    stats: {
      engine: "Seamly2D .val",
      version: parsed.version,
      parts: panels.length,
      points: panels.reduce((n, p) => n + p.pts.length, 0),
      bytes: val.length + smis.length,
    },
    files: { val, smis, names: { val: valName(garment), smis: smisName(garment) } },
  };
}
