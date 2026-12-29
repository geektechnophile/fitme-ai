import { motion } from "framer-motion";
import { blockMetrics } from "../../data/blocks.js";

/**
 * The 2D pattern window.
 *
 * The pieces come out of `src/data/blocks.js` already drafted in **centimetres** from
 * the body measurements, so this file only has to lay them out and annotate them the
 * way a CAD system prints its 2D view:
 *
 *   — solid   cutting line (allowance included)
 *   ┄ dashed  seam line, offset inward by the block's allowance
 *   ↕ arrow   straight grain
 *   ticks     notches — the same tick appears on the seam it has to meet
 *   ⊙         drill hole (dart point)
 *   ⌐ FOLD    cut on the fold: the edge is a centre line
 *
 * Every piece sits at **one shared scale**, so a ruler laid against the sheet reads
 * true, and the printed dimensions are the numbers the draft was built from.
 */

const SHEET_W = 500;
const SPEC_W = 106;
const SPEC_X = SHEET_W - SPEC_W - 10;
const BOARD_W = SPEC_X - 18;
const BOARD_H = 340;
const PAD_X = 16;
const PAD_TOP = 9;
const LABEL_H = 25;
const GAP = 14;

const INK = "#1c1b17";
const INK_SOFT = "rgba(28,27,23,0.62)";
const INK_FAINT = "rgba(28,27,23,0.34)";

/* ------------------------------------------------------------------ geometry */

const bounds = (pts) => {
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const minX = Math.min(...xs);
  const minY = Math.min(...ys);
  return { minX, minY, w: Math.max(...xs) - minX, h: Math.max(...ys) - minY };
};

const toPath = (pts) => `M ${pts.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join(" L ")} Z`;

const area = (pts) => {
  let a = 0;
  for (let i = 0; i < pts.length; i += 1) {
    const [x1, y1] = pts[i];
    const [x2, y2] = pts[(i + 1) % pts.length];
    a += x1 * y2 - x2 * y1;
  }
  return a / 2;
};

/**
 * Seam line: every point slides along the *smoothed* local normal. Tangents averaged
 * over a small window give a rounded, stable join at corners — a mitre offset tears
 * itself apart on a shoulder point or a dart V, which is why this is not a mitre.
 */
function offsetPolygon(pts, d, win = 3) {
  const n = pts.length;
  return pts.map((p, i) => {
    const a = pts[(i - win + n) % n];
    const b = pts[(i + win) % n];
    const tx = b[0] - a[0];
    const ty = b[1] - a[1];
    const len = Math.hypot(tx, ty) || 1;
    return [p[0] - (ty / len) * d, p[1] + (tx / len) * d];
  });
}

/** Drop points closer than `min` — the offset maths is unstable on hairline edges. */
function simplify(pts, min) {
  const out = [pts[0]];
  for (let i = 1; i < pts.length; i += 1) {
    const last = out[out.length - 1];
    if (Math.hypot(pts[i][0] - last[0], pts[i][1] - last[1]) >= min) out.push(pts[i]);
  }
  return out.length >= 3 ? out : pts;
}

const inward = (pts, d) => {
  const a = offsetPolygon(pts, d);
  const b = offsetPolygon(pts, -d);
  return Math.abs(area(a)) < Math.abs(area(b)) ? a : b;
};

/* -------------------------------------------------------------------- layout */

function pack(pieces, s) {
  const placed = [];
  let x = 0;
  let y = 0;
  let rowH = 0;
  let widest = 0;

  for (const p of pieces) {
    const b = bounds(p.pts);
    const w = b.w * s;
    const h = b.h * s;
    const leftPad = p.onFold ? 11 : 0; // room for the fold rule and its label
    const box = w + PAD_X * 2 + leftPad;
    if (box > BOARD_W) return null;
    if (x > 0 && x + box > BOARD_W) {
      x = 0;
      y += rowH + GAP;
      rowH = 0;
    }
    placed.push({ p, b, x: x + leftPad, y, w, h, box });
    x += box + GAP;
    widest = Math.max(widest, x - GAP);
    rowH = Math.max(rowH, h + PAD_TOP + LABEL_H);
  }
  return { placed, height: y + rowH, widest };
}

/** One scale for the whole sheet, chosen to fill the board without overflowing it. */
function fitScale(pieces) {
  for (let s = 2.6; s >= 0.45; s -= 0.05) {
    const packed = pack(pieces, s);
    if (packed && packed.height <= BOARD_H && packed.widest <= BOARD_W) return { ...packed, s };
  }
  const fallback = pack(pieces, 0.45);
  return { ...(fallback || { placed: [], height: 0 }), s: 0.45 };
}

/* ---------------------------------------------------------------- fragments */

function Grainline({ h, w }) {
  const cx = w * 0.5;
  const top = h * 0.16;
  const bottom = h * 0.84;
  return (
    <g stroke={INK_SOFT} strokeWidth="0.7" fill="none">
      <line x1={cx} y1={top} x2={cx} y2={bottom} />
      <path d={`M ${cx} ${top} l -2.1 3.4 M ${cx} ${top} l 2.1 3.4`} />
      <path d={`M ${cx} ${bottom} l -2.1 -3.4 M ${cx} ${bottom} l 2.1 -3.4`} />
      <text
        x={cx - 3.2}
        y={(top + bottom) / 2}
        transform={`rotate(-90 ${cx - 3.2} ${(top + bottom) / 2})`}
        textAnchor="middle"
        fill={INK_SOFT}
        stroke="none"
        fontSize="4.4"
        letterSpacing="1"
      >
        GRAIN
      </text>
    </g>
  );
}

function Dimension({ x1, y1, x2, y2, value }) {
  const horizontal = Math.abs(y2 - y1) < Math.abs(x2 - x1);
  const mx = (x1 + x2) / 2;
  const my = (y1 + y2) / 2;
  return (
    <g stroke={INK_FAINT} strokeWidth="0.6" fill={INK_SOFT}>
      <line x1={x1} y1={y1} x2={x2} y2={y2} />
      {horizontal ? (
        <>
          <line x1={x1} y1={y1 - 3} x2={x1} y2={y1 + 3} />
          <line x1={x2} y1={y2 - 3} x2={x2} y2={y2 + 3} />
          <text x={mx} y={y1 - 2.6} textAnchor="middle" stroke="none" fontSize="5" letterSpacing="0.4">
            {value}
          </text>
        </>
      ) : (
        <>
          <line x1={x1 - 3} y1={y1} x2={x1 + 3} y2={y1} />
          <line x1={x2 - 3} y1={y2} x2={x2 + 3} y2={y2} />
          <text
            x={x1 + 3.2}
            y={my}
            transform={`rotate(-90 ${x1 + 3.2} ${my})`}
            textAnchor="middle"
            stroke="none"
            fontSize="5"
            letterSpacing="0.4"
          >
            {value}
          </text>
        </>
      )}
    </g>
  );
}

/* --------------------------------------------------------------------- sheet */

/**
 * The drafting sheet.
 *
 * `panels` overrides the garment's own cut with another engine's output (the picker on
 * the drafting screen), and `source` is what the sheet prints in its spec column so the
 * two are never confused: ATELIER, FS-CORE or SEAMLY. `agent` adds one line of the same:
 * how many drafting passes the planner needed and how many checks held. `measurements`
 * carries the agent's revised fit numbers, so the spec column always agrees with the cut
 * that was actually drafted.
 */
export default function PatternSheet({
  garment,
  instant = false,
  panels,
  source,
  agent,
  measurements,
  draftNote = null,
  stamp,
  released = null,
  checks = null,
  figure = null,
  layer = null,
  production = false,
}) {
  if (!garment) return null;

  const pieces = panels && panels.length ? panels : garment.pattern.panels;
  const sourceCode = source || "ATELIER";
  const agentNote = agent ? `AGENT ${agent.passes}P · ${agent.checks}` : null;
  const { placed, s, height } = fitScale(pieces);

  // the production band: a title block, the cut ticket and the QC stamp along the bottom
  const BAND = production ? 114 : 0;
  const M = blockMetrics(measurements || garment.measurements);
  const accent = garment.accent;
  const saCm = pieces[0]?.saCm ?? M.sa_cm ?? 1;
  const totalParts = pieces.reduce((n, p) => n + p.count, 0);
  const saText = `${saCm.toFixed(1)} CM`;

  const barCm = Math.max(10, Math.ceil(46 / s / 10) * 10);

  const sheetH = Math.max(196, Math.round(height) + 52);

  const rows = [
    ["BUST", M.bust_cm],
    ["WAIST", M.waist_cm],
    ["HIP", M.hip_cm],
    ["EASE", `+${M.ease_cm}`],
    ["LENGTH", M.length_cm],
    ["SLEEVE", M.sleeve_cm],
    ["SHOULDER", M.shoulder_cm],
    ["NECK", M.neck_cm],
    ["ARMHOLE", M.armhole_cm],
    ["HEM", M.hem_cm],
  ].filter(([, v]) => v !== 0);

  // the cut ticket starts under the measurement/stat column and lists every piece
  const TICKET_TOP = 30 + rows.length * 11 + 96;
  const ticketBottom = TICKET_TOP + 22 + pieces.length * 8.6;
  const SHEET_H = Math.max(sheetH, ticketBottom + 12) + BAND;

  const draw = (i) =>
    instant
      ? {}
      : {
          initial: { pathLength: 0 },
          animate: { pathLength: 1 },
          transition: { duration: 0.65, delay: 0.05 + i * 0.07, ease: "linear" },
        };

  return (
    <svg
      viewBox={`0 0 ${SHEET_W} ${SHEET_H}`}
      className="pattern-sheet"
      preserveAspectRatio="xMidYMid meet"
      role="img"
      aria-label={`${garment.name} pattern: ${pieces.length} pieces, ${totalParts} cut parts, 1 to ${s.toFixed(2)} scale, bust ${M.bust_cm} centimetres${stamp ? `, ${stamp}` : ""}${released === false ? ", not released" : ""}`}
    >
      {/* --------------------------------------------------------- QC stamp */}
      {stamp && (
        <g transform={`translate(${SHEET_W} 6)`} textAnchor="end">
          <text x="0" y="0" fontSize="5.6" letterSpacing="1.2" fill={released === false ? INK : accent}>
            {released === false ? "NOT RELEASED" : "RELEASED"} · {stamp}
          </text>
          <line x1="-104" y1="3" x2="0" y2="3" stroke={released === false ? INK : accent} strokeWidth="0.7" />
        </g>
      )}

      {/* ------------------------------------------------------------- legend */}
      <g transform={`translate(0 ${13})`} fill={INK_SOFT} stroke={INK_SOFT} fontSize="5" letterSpacing="1.05">
        <line x1="0" y1="-1.7" x2="13" y2="-1.7" strokeWidth="1" />
        <text x="16" y="0" stroke="none">CUT LINE</text>
        <line x1="60" y1="-1.7" x2="73" y2="-1.7" strokeWidth="0.8" strokeDasharray="2.4 2" />
        <text x="76" y="0" stroke="none">SEAM</text>
        <line x1="104" y1="-1.7" x2="117" y2="-1.7" strokeWidth="0.8" />
        <path d="M 104 -1.7 l 2.2 -1.8 M 104 -1.7 l 2.2 1.8" fill="none" strokeWidth="0.8" />
        <text x="120" y="0" stroke="none">GRAIN</text>
        <line x1="150" y1="-4.4" x2="150" y2="0.8" strokeWidth="1.8" />
        <text x="155" y="0" stroke="none">NOTCH</text>
        <circle cx="188" cy="-1.4" r="1.6" strokeWidth="0.7" fill="none" />
        <text x="193" y="0" stroke="none">DRILL</text>
        <line x1="226" y1="-4.2" x2="226" y2="0.8" strokeWidth="0.9" strokeDasharray="3 2.2" stroke={accent} />
        <text x="231" y="0" stroke="none" fill={accent}>
          ON FOLD
        </text>
      </g>

      {/* ------------------------------------------------------------- pieces */}
      {placed.map(({ p, b, x, y, w, h }, i) => {
        const local = p.pts.map(([px, py]) => [(px - b.minX) * s, (py - b.minY) * s]);
        const seam = inward(simplify(local, 2.2), saCm * s);
        const widthCm = Math.round(b.w);
        const heightCm = Math.round(b.h);

        return (
          <g key={p.name + i} transform={`translate(${x + PAD_X} ${y + 24 + PAD_TOP})`}>
            <motion.path d={toPath(local)} fill="none" stroke={INK} strokeWidth="1.05" strokeLinejoin="round" {...draw(i)} />
            <motion.path
              d={toPath(seam)}
              fill="none"
              stroke={INK_FAINT}
              strokeWidth="0.65"
              strokeDasharray="2.4 2"
              {...(instant ? {} : { initial: { opacity: 0 }, animate: { opacity: 1 }, transition: { delay: 0.35 + i * 0.07 } })}
            />

            {h > 26 && w > 12 && <Grainline h={h} w={w} />}

            {p.notches.map(([nx, ny, ang], k) => {
              const px = (nx - b.minX) * s;
              const py = (ny - b.minY) * s;
              const rad = ((ang ?? 90) * Math.PI) / 180;
              const dx = Math.cos(rad) * 2.6;
              const dy = Math.sin(rad) * 2.6;
              return <line key={k} x1={px - dx} y1={py - dy} x2={px + dx} y2={py + dy} stroke={INK} strokeWidth="1.2" />;
            })}

            {(p.marks || []).map(([mx, my], k) => (
              <line
                key={`b${k}`}
                x1={(mx - b.minX) * s - 1.6}
                y1={(my - b.minY) * s}
                x2={(mx - b.minX) * s + 1.6}
                y2={(my - b.minY) * s}
                stroke={INK_SOFT}
                strokeWidth="0.9"
              />
            ))}

            {(p.darts || []).map((d, k) => {
              const ax = (d.apex[0] - b.minX) * s;
              const ay = (d.apex[1] - b.minY) * s;
              const p1x = (d.a[0] - b.minX) * s;
              const p1y = (d.a[1] - b.minY) * s;
              const p2x = (d.b[0] - b.minX) * s;
              const p2y = (d.b[1] - b.minY) * s;
              return (
                <g key={`d${k}`} fill="none" stroke={INK} strokeWidth="0.6">
                  <path d={`M ${p1x} ${p1y} L ${ax} ${ay} L ${p2x} ${p2y}`} />
                  <circle cx={ax} cy={ay} r="1.1" fill={INK} stroke="none" />
                  <line x1={p1x} y1={p1y} x2={p2x} y2={p2y} strokeDasharray="2 1.6" stroke={INK_FAINT} />
                </g>
              );
            })}

            {p.onFold && (
              <g stroke={accent} strokeWidth="0.7" fill={accent}>
                <line x1={-5} y1={0} x2={-5} y2={h} strokeDasharray="3 2.4" />
                <path
                  d={`M -11 ${h * 0.2} l 4 0 M -11 ${h * 0.2} l 1.8 -1.5 M -11 ${h * 0.2} l 1.8 1.5 M -11 ${h * 0.8} l 4 0 M -7 ${h * 0.8} l -1.8 -1.5 M -7 ${h * 0.8} l -1.8 1.5`}
                  fill="none"
                />
                <text
                  x={-12.6}
                  y={h * 0.5}
                  transform={`rotate(-90 -12.6 ${h * 0.5})`}
                  textAnchor="middle"
                  stroke="none"
                  fontSize="4.2"
                  letterSpacing="0.9"
                >
                  ON FOLD
                </text>
              </g>
            )}

            <Dimension x1={0} y1={h + 6} x2={w} y2={h + 6} value={`${widthCm} CM`} />
            <Dimension x1={w + 10} y1={0} x2={w + 10} y2={h} value={`${heightCm} CM`} />

            <g fontSize="5.4" fill={INK} letterSpacing="0.8">
              <text x="0" y={h + LABEL_H - 7} stroke="none">
                {p.code} · {p.label}
              </text>
              <text x="0" y={h + LABEL_H - 0.6} fontSize="4.4" fill={INK_SOFT} stroke="none" letterSpacing="0.5">
                {p.onFold ? `CUT ${p.count} · ON FOLD` : `CUT ${p.count} · SA ${saText}`}
              </text>
            </g>
          </g>
        );
      })}

      {/* --------------------------------------------------------- scale rule */}
      <g transform={`translate(2 ${SHEET_H - 11 - BAND})`} stroke={INK} fill={INK_SOFT} fontSize="4.4" letterSpacing="0.8">
        <line x1="0" y1="0" x2={barCm * s} y2="0" strokeWidth="1" />
        {Array.from({ length: barCm / 10 + 1 }, (_, i) => (
          <line key={i} x1={i * 10 * s} y1={i % (barCm / 10) === 0 ? -2.8 : -1.7} x2={i * 10 * s} y2="0" strokeWidth="0.8" />
        ))}
        <text x={barCm * s + 3} y="0" stroke="none">
          {barCm} CM
        </text>
      </g>

      {/* --------------------------------------------------------- spec block */}
      <g transform={`translate(${SPEC_X} ${30})`}>
        <line x1="0" y1="0" x2={SPEC_W} y2="0" stroke={INK} strokeWidth="0.9" />
        <text x="0" y="-5.5" fontSize="5.2" fill={accent} letterSpacing="1.3">
          MEASUREMENTS · CM
        </text>
        {rows.map(([label, value], i) => (
          <g key={label} transform={`translate(0 ${11 + i * 11})`}>
            <text x="0" y="0" fontSize="5.2" fill={INK_SOFT} letterSpacing="1">
              {label}
            </text>
            <text x={SPEC_W} y="0" fontSize="6" fill={INK} textAnchor="end" letterSpacing="0.3">
              {value}
            </text>
            <line x1="0" y1="5.5" x2={SPEC_W} y2="5.5" stroke={INK_FAINT} strokeWidth="0.4" strokeDasharray="1.6 2.4" />
          </g>
        ))}

        <line x1="0" y1={12 + rows.length * 11} x2={SPEC_W} y2={12 + rows.length * 11} stroke={INK} strokeWidth="0.9" />

        {[
          ["PIECES", pieces.length],
          ["CUT PARTS", totalParts],
          ["FABRIC", garment.gsm ? `${garment.gsm} GSM` : "—"],
          ["ALLOW", saText],
        ].map(([label, value], i) => (
          <g key={label} transform={`translate(0 ${23 + rows.length * 11 + i * 10.5})`}>
            <text x="0" y="0" fontSize="4.9" fill={INK_SOFT} letterSpacing="0.9">
              {label}
            </text>
            <text x={SPEC_W} y="0" fontSize="5.5" fill={INK} textAnchor="end" letterSpacing="0.3">
              {value}
            </text>
          </g>
        ))}

        {/* which source drafted this, and what the agent needed to get there */}
        <text x="0" y={30 + rows.length * 11 + 42} fontSize="4.4" fill={INK_FAINT} letterSpacing="0.9">
          BLOCK {garment.kind.toUpperCase()} · {sourceCode}
        </text>
        {agentNote && (
          <text x="0" y={30 + rows.length * 11 + 51} fontSize="4.4" fill={accent} letterSpacing="0.9">
            {agentNote}
          </text>
        )}
        {/* the engine's own line: which published design, or which .val, drafted this */}
        {draftNote && !production && (
          <text x="0" y={30 + rows.length * 11 + (agentNote ? 60 : 51)} fontSize="3.8" fill={INK_FAINT} letterSpacing="0.6">
            {String(draftNote).toUpperCase().slice(0, 44)}
          </text>
        )}
      </g>

      {/* ------------------------------------------------------- cut ticket */}
      <g transform={`translate(${SPEC_X} ${TICKET_TOP})`} fontSize="4.6" letterSpacing="0.7">
        <line x1="0" y1="0" x2={SPEC_W} y2="0" stroke={INK} strokeWidth="0.9" />
        <text x="0" y="-5" fill={accent} fontSize="4.8" letterSpacing="1.2">
          CUT TICKET
        </text>
        <text x={SPEC_W} y="-5" fill={INK_SOFT} textAnchor="end" letterSpacing="0.8">
          {totalParts} PARTS
        </text>
        {pieces.map((p, i) => (
          <g key={`t${p.code}`} transform={`translate(0 ${12 + i * 8.6})`}>
            <text x="0" y="0" fill={INK} fontSize="5" letterSpacing="0.4">
              {p.code}
            </text>
            <text x="12" y="0" fill={INK_SOFT} fontSize="4.3" letterSpacing="0.3">
              {String(p.label).slice(0, 17)}
            </text>
            <text x={SPEC_W} y="0" fill={INK} textAnchor="end" fontSize="4.6">
              ×{p.count}
            </text>
            <line x1="0" y1="3" x2={SPEC_W} y2="3" stroke={INK_FAINT} strokeWidth="0.35" strokeDasharray="1.4 2.6" />
          </g>
        ))}
      </g>

      {/* --------------------------------------------------- production band */}
      {production && (
        <g transform={`translate(0 ${SHEET_H - BAND})`}>
          <line x1="0" y1="0" x2={SHEET_W} y2="0" stroke={INK} strokeWidth="0.9" />

          {/* title block */}
          <g transform="translate(0 20)" fontSize="4.6" letterSpacing="0.8">
            <text x="0" y="0" fill={accent} fontSize="5.4" letterSpacing="1.6">
              LOOMSPIRE · PATTERN SERVICE
            </text>
            <text x="0" y="17" fill={INK} fontSize="10" letterSpacing="0.6">
              {garment.name.toUpperCase()}
            </text>
            <text x="0" y="29" fill={INK_SOFT} fontSize="4.4" letterSpacing="0.5">
              {garment.kind.toUpperCase()} · {(figure?.label || garment.figureId || "").toUpperCase()} / {(layer?.label || garment.layerId || "").toUpperCase()} · {garment.fabric.toUpperCase()} {garment.gsm ? `${garment.gsm} GSM` : ""}
            </text>
            <text x="0" y="38" fill={INK_SOFT} fontSize="4.2" letterSpacing="0.5">
              SOURCE {sourceCode} · SCALE 1:{s.toFixed(2)} · SA {saText} · SHEET 1/1
            </text>
            {draftNote && (
              <text x="0" y="76" fill={INK_FAINT} fontSize="4" letterSpacing="0.4">
                {draftNote.toUpperCase()}
              </text>
            )}
            <text x="0" y="47" fill={INK_FAINT} fontSize="4" letterSpacing="0.5">
              TOLERANCE ±2 MM ON CUT · NOTCHES MUST MATCH ACROSS SEAMS · GRAIN ALONG THE ARROW
            </text>
            {agentNote && (
              <text x="0" y="55" fill={accent} fontSize="4.2" letterSpacing="0.6">
                {agentNote} · BLOCK {garment.kind.toUpperCase()} · {sourceCode}
              </text>
            )}
            <text x="0" y="66" fill={INK_SOFT} fontSize="4.1" letterSpacing="0.45">
              QC {(checks || []).filter((c) => !c.pass).map((c) => `${c.id.toUpperCase()} ${c.severity === "warn" ? "NOTE" : "FAIL"}`).slice(0, 5).join(" · ") || "ALL CHECKS HELD"}
            </text>
          </g>

          {/* QC stamp */}
          <g transform={`translate(${SHEET_W - 128} ${BAND * 0.52}) rotate(-3)`}>
            <rect x="-58" y="-17" width="116" height="34" fill="none" stroke={released === false ? INK : accent} strokeWidth="1.4" />
            <rect x="-55" y="-14" width="110" height="28" fill="none" stroke={released === false ? INK : accent} strokeWidth="0.5" />
            <text x="0" y="-4.5" textAnchor="middle" fontSize="7.2" fill={released === false ? INK : accent} letterSpacing="2.2">
              {released === false ? "NOT RELEASED" : "RELEASED"}
            </text>
            {/* the three lines inside the stamp are spaced off the box edges, not off each
                other: the QC line carries the verdict and the validator line has to clear it */}
            <text x="0" y="3.8" textAnchor="middle" fontSize="4.4" fill={INK_SOFT} letterSpacing="1">
              {stamp || "QC"}
            </text>
            <text x="0" y="11" textAnchor="middle" fontSize="3.1" fill={INK_FAINT} letterSpacing="0.8">
              VALIDATOR · CUT AUTHENTICITY
            </text>
          </g>
        </g>
      )}
    </svg>
  );
}
