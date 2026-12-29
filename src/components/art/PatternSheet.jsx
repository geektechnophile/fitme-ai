import { motion } from "framer-motion";

/**
 * The 2D pattern window, drawn the way a CAD system (CLO3D, Optitex) prints it:
 *
 *   — solid = cutting line (the outline that gets cut)
 *   ┄ dashed = seam line, inset by the seam allowance
 *   ↕ arrow = straight grain
 *   ticks = notches, drilled holes = dart / bust points
 *   every piece carries its name, cut count and block size in centimetres
 *
 * The sheet is ink on paper — no fills — and it is the one place in the app where
 * words are allowed, because a measurement is data, and a pattern without numbers
 * is decoration.
 */

const SHEET_W = 460;
const SPEC_W = 104;
const SPEC_X = SHEET_W - SPEC_W - 10;
const BOARD_W = SPEC_X - 18;
const PAD_X = 19;
const PAD_TOP = 13;
const LABEL_H = 30;
const GAP = 12;
const MAX_PIECE = 92;
const SA_UNITS = 5.2;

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

const centroid = (pts) => [
  pts.reduce((a, p) => a + p[0], 0) / pts.length,
  pts.reduce((a, p) => a + p[1], 0) / pts.length,
];

/** Inset a panel by `d` units — the seam line inside the cutting line. */
function inset(pts, d) {
  const [cx, cy] = centroid(pts);
  return pts.map(([x, y]) => {
    const vx = x - cx;
    const vy = y - cy;
    const len = Math.hypot(vx, vy) || 1;
    const k = Math.max(0, 1 - d / len);
    return [cx + vx * k, cy + vy * k];
  });
}

/** Lay the pieces out in rows inside the board area, reserving room for annotations. */
function layout(panels) {
  const placed = [];
  let x = 0;
  let y = 0;
  let rowH = 0;
  let maxRawH = 1;

  panels.forEach((panel) => {
    const b = bounds(panel.pts);
    const s = Math.min(1.25, MAX_PIECE / Math.max(b.w, b.h));
    const w = b.w * s;
    const h = b.h * s;
    maxRawH = Math.max(maxRawH, b.h);
    const boxW = w + PAD_X * 2;
    if (x > 0 && x + boxW > BOARD_W) {
      x = 0;
      y += rowH + GAP;
      rowH = 0;
    }
    placed.push({ panel, b, s, w, h, x, y });
    x += boxW + GAP;
    rowH = Math.max(rowH, h + PAD_TOP + LABEL_H);
  });

  return { placed, height: y + rowH + 8, maxRawH };
}

/* ------------------------------------------------------------------ fragments */

function Grainline({ w, h }) {
  const cx = w * 0.5;
  const top = h * 0.16;
  const bottom = h * 0.84;
  return (
    <g stroke={INK_SOFT} strokeWidth="0.7" fill="none">
      <line x1={cx} y1={top} x2={cx} y2={bottom} />
      <path d={`M ${cx} ${top} l -2.1 3.4 M ${cx} ${top} l 2.1 3.4`} />
      <path d={`M ${cx} ${bottom} l -2.1 -3.4 M ${cx} ${bottom} l 2.1 -3.4`} />
      <text
        x={cx - 3.4}
        y={(top + bottom) / 2}
        transform={`rotate(-90 ${cx - 3.4} ${(top + bottom) / 2})`}
        textAnchor="middle"
        fill={INK_SOFT}
        stroke="none"
        fontSize="4.6"
        letterSpacing="1.1"
      >
        GRAIN
      </text>
    </g>
  );
}

function Dimension({ x1, y1, x2, y2, value, flip = false }) {
  const horizontal = Math.abs(y2 - y1) < Math.abs(x2 - x1);
  const mx = (x1 + x2) / 2;
  const my = (y1 + y2) / 2;
  const tick = 3;
  return (
    <g stroke={INK_FAINT} strokeWidth="0.6" fill={INK_SOFT}>
      <line x1={x1} y1={y1} x2={x2} y2={y2} />
      {horizontal ? (
        <>
          <line x1={x1} y1={y1 - tick} x2={x1} y2={y1 + tick} />
          <line x1={x2} y1={y2 - tick} x2={x2} y2={y2 + tick} />
          <text x={mx} y={y1 - 2.6} textAnchor="middle" stroke="none" fontSize="5.1" letterSpacing="0.4">
            {value}
          </text>
        </>
      ) : (
        <>
          <line x1={x1 - tick} y1={y1} x2={x1 + tick} y2={y1} />
          <line x1={x2 - tick} y1={y2} x2={x2 + tick} y2={y2} />
          <text
            x={x1 + 3.4}
            y={my}
            transform={`rotate(-90 ${x1 + 3.4} ${my})`}
            textAnchor="middle"
            stroke="none"
            fontSize="5.1"
            letterSpacing="0.4"
          >
            {value}
          </text>
        </>
      )}
      {flip ? null : null}
    </g>
  );
}

/* --------------------------------------------------------------------- sheet */

export default function PatternSheet({ garment, instant = false }) {
  if (!garment) return null;

  const panels = garment.pattern.panels;
  const { placed, height, maxRawH } = layout(panels);
  const m = garment.measurements;
  // one consistent drafting scale: the longest piece *is* the garment length
  const cmPerUnit = m.length_cm / Math.max(maxRawH, 1);
  const accent = garment.accent;
  const totalParts = panels.reduce((n, p) => n + p.count, 0);
  const H = Math.max(height + PAD_TOP + 12, 210);
  const saText = `${(m.sa_cm ?? 1).toFixed(1)} CM SA`;

  const rows = [
    ["BUST", m.bust_cm],
    ["WAIST", m.waist_cm],
    ["HIP", m.hip_cm],
    ["EASE", `+${m.ease_cm}`],
    ["LENGTH", m.length_cm],
    ["SLEEVE", m.sleeve_cm],
    ["SHOULDER", m.shoulder_cm],
    ["HEM", m.hem_cm],
  ].filter(([, value]) => value !== 0 && value !== "0");

  const draw = (i) =>
    instant
      ? {}
      : {
          initial: { pathLength: 0, opacity: 1 },
          animate: { pathLength: 1, opacity: 1 },
          transition: { duration: 0.7, delay: 0.05 + i * 0.09, ease: "linear" },
        };

  return (
    <svg
      viewBox={`0 0 ${SHEET_W} ${H}`}
      className="pattern-sheet"
      preserveAspectRatio="xMidYMid meet"
      role="img"
      aria-label={`${garment.name} pattern: ${panels.length} pieces, ${totalParts} cut parts, bust ${m.bust_cm} centimetres`}
    >
      {/* ------------------------------------------------------------- legend */}
      <g transform={`translate(0 ${PAD_TOP - 2})`} fill={INK_SOFT} stroke={INK_SOFT} fontSize="5" letterSpacing="1.1">
        <line x1="0" y1="-1.7" x2="13" y2="-1.7" strokeWidth="1" />
        <text x="16" y="0" stroke="none">CUT LINE</text>
        <line x1="60" y1="-1.7" x2="73" y2="-1.7" strokeWidth="0.8" strokeDasharray="2.4 2" />
        <text x="76" y="0" stroke="none">SEAM LINE</text>
        <line x1="132" y1="-1.7" x2="145" y2="-1.7" strokeWidth="0.8" />
        <path d="M 132 -1.7 l 2.2 -1.8 M 132 -1.7 l 2.2 1.8" fill="none" strokeWidth="0.8" />
        <text x="148" y="0" stroke="none">GRAIN</text>
        <line x1="186" y1="-4.4" x2="186" y2="0.8" strokeWidth="1.8" />
        <text x="192" y="0" stroke="none">NOTCH</text>
        <line x1="240" y1="-4.2" x2="240" y2="0.8" strokeWidth="0.9" strokeDasharray="3 2.2" stroke={accent} />
        <text x="244" y="0" stroke="none" fill={accent}>
          FOLD
        </text>
      </g>

      {/* ------------------------------------------------------------- pieces */}
      {placed.map((piece, i) => {
        const { panel, b, s, w, h, x, y } = piece;
        const local = panel.pts.map(([px, py]) => [(px - b.minX) * s, (py - b.minY) * s]);
        const seam = inset(local, SA_UNITS);
        const widthCm = Math.round(b.w * cmPerUnit);
        const heightCm = Math.round(b.h * cmPerUnit);

        return (
          <g key={panel.name + i} transform={`translate(${x + PAD_X} ${PAD_TOP + 10 + y + PAD_TOP})`}>
            {/* the sheet's own annotation frame */}
            <motion.path
              d={toPath(local)}
              fill="none"
              stroke={INK}
              strokeWidth="1.05"
              strokeLinejoin="round"
              {...draw(i)}
            />
            <motion.path
              d={toPath(seam)}
              fill="none"
              stroke={INK_FAINT}
              strokeWidth="0.65"
              strokeDasharray="2.4 2"
              {...(instant ? {} : { initial: { opacity: 0 }, animate: { opacity: 1 }, transition: { delay: 0.4 + i * 0.08 } })}
            />

            <Grainline w={w} h={h} />

            {/* notches on both sides, drill hole at the bust point */}
            <line x1={-2.4} y1={h * 0.46} x2={2.4} y2={h * 0.46} stroke={INK} strokeWidth="1.3" />
            <line x1={w - 2.4} y1={h * 0.46} x2={w + 2.4} y2={h * 0.46} stroke={INK} strokeWidth="1.3" />
            <circle cx={w * 0.54} cy={h * 0.4} r="1.5" fill="none" stroke={INK_SOFT} strokeWidth="0.6" />
            <path
              d={`M ${w * 0.54 - 3} ${h * 0.4} h 6 M ${w * 0.54} ${h * 0.4 - 3} v 6`}
              stroke={INK_FAINT}
              strokeWidth="0.45"
              fill="none"
            />

            {/* on-fold mark */}
            {panel.onFold && (
              <g stroke={accent} strokeWidth="0.7" fill={accent}>
                <line x1={-5} y1={0} x2={-5} y2={h} strokeDasharray="3 2.4" />
                <path
                  d={`M -12 ${h * 0.22} l 4 0 M -12 ${h * 0.22} l 1.8 -1.6 M -12 ${h * 0.22} l 1.8 1.6 M -12 ${h * 0.78} l 4 0 M -8 ${h * 0.78} l -1.8 -1.6 M -8 ${h * 0.78} l -1.8 1.6`}
                  fill="none"
                />
                <text
                  x={-13.5}
                  y={h * 0.5}
                  transform={`rotate(-90 -13.5 ${h * 0.5})`}
                  textAnchor="middle"
                  stroke="none"
                  fontSize="4.5"
                  letterSpacing="1"
                >
                  ON FOLD
                </text>
              </g>
            )}

            {/* dimensions, in centimetres */}
            <Dimension x1={0} y1={h + 7} x2={w} y2={h + 7} value={`${widthCm} CM`} />
            <Dimension x1={w + 11} y1={0} x2={w + 11} y2={h} value={`${heightCm} CM`} />

            {/* piece label block */}
            <g fontSize="6" fill={INK} letterSpacing="0.9">
              <text x="0" y={h + LABEL_H - 10} stroke="none">
                {panel.label}
              </text>
              <text x="0" y={h + LABEL_H - 2.4} fontSize="4.9" fill={INK_SOFT} stroke="none" letterSpacing="0.6">
                {panel.onFold ? `CUT ${panel.count} · ON FOLD` : `CUT ${panel.count}`}
              </text>
            </g>
          </g>
        );
      })}

      {/* --------------------------------------------------------- spec block */}
      <g transform={`translate(${SPEC_X} ${PAD_TOP + 16})`}>
        <line x1="0" y1="0" x2={SPEC_W} y2="0" stroke={INK} strokeWidth="0.9" />
        <text x="0" y="-5.5" fontSize="5.4" fill={accent} letterSpacing="1.4">
          MEASUREMENTS · CM
        </text>
        {rows.map(([label, value], i) => (
          <g key={label} transform={`translate(0 ${11 + i * 11.5})`}>
            <text x="0" y="0" fontSize="5.4" fill={INK_SOFT} letterSpacing="1.1">
              {label}
            </text>
            <text x={SPEC_W} y="0" fontSize="6.2" fill={INK} textAnchor="end" letterSpacing="0.3">
              {value}
            </text>
            <line x1="0" y1="5.5" x2={SPEC_W} y2="5.5" stroke={INK_FAINT} strokeWidth="0.4" strokeDasharray="1.6 2.4" />
          </g>
        ))}

        <line x1="0" y1={12 + rows.length * 11.5} x2={SPEC_W} y2={12 + rows.length * 11.5} stroke={INK} strokeWidth="0.9" />

        {[
          ["PIECES", panels.length],
          ["CUT PARTS", totalParts],
          ["FABRIC", garment.gsm ? `${garment.gsm} GSM` : "—"],
          ["ALLOW", saText.replace(" CM SA", " CM")],
        ].map(([label, value], i) => (
          <g key={label} transform={`translate(0 ${25 + rows.length * 11.5 + i * 11})`}>
            <text x="0" y="0" fontSize="5" fill={INK_SOFT} letterSpacing="1">
              {label}
            </text>
            <text x={SPEC_W} y="0" fontSize="5.6" fill={INK} textAnchor="end" letterSpacing="0.4">
              {value}
            </text>
          </g>
        ))}

        <text x="0" y={30 + rows.length * 11.5 + 44} fontSize="4.6" fill={INK_FAINT} letterSpacing="1">
          BLOCK {garment.kind.toUpperCase()}
        </text>
      </g>
    </svg>
  );
}
