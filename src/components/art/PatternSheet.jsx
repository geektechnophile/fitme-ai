import { motion } from "framer-motion";

/**
 * The drafting sheet, drawn as a blueprint: cyan vector lines on the dark panel, the
 * seam allowance in the accent colour. Panels are plain polygons — the point is legible
 * geometry, not a solved block — and there is not a single label on the sheet.
 */

const SHEET_W = 300;

function bounds(pts) {
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const minX = Math.min(...xs);
  const minY = Math.min(...ys);
  return { minX, minY, w: Math.max(...xs) - minX, h: Math.max(...ys) - minY };
}

const scalePoints = (pts, s) => pts.map(([x, y]) => [x * s, y * s]);
const toPath = (pts) => `M ${pts.map(([x, y]) => `${x.toFixed(1)} ${y.toFixed(1)}`).join(" L ")} Z`;

/** Outward offset of a polygon by `d` units (circular approx) — the seam allowance. */
function expand(pts, d) {
  const cx = pts.reduce((a, p) => a + p[0], 0) / pts.length;
  const cy = pts.reduce((a, p) => a + p[1], 0) / pts.length;
  return pts.map(([x, y]) => {
    const vx = x - cx;
    const vy = y - cy;
    const len = Math.hypot(vx, vy) || 1;
    return [x + (vx / len) * d, y + (vy / len) * d];
  });
}

/** Lay panels out in rows of at most SHEET_W, growing the sheet downwards. */
function layout(panels) {
  const gap = 24;
  let x = 14;
  let y = 14;
  let rowH = 0;
  const placed = panels.map((panel) => {
    const b = bounds(panel.pts);
    const s = Math.min(1.15, 108 / Math.max(b.w, b.h));
    const w = b.w * s;
    const h = b.h * s;
    if (x + w > SHEET_W - 10) {
      x = 14;
      y += rowH + gap;
      rowH = 0;
    }
    const item = { ...panel, b, s, x, y, w, h };
    x += w + 22;
    rowH = Math.max(rowH, h);
    return item;
  });
  return { placed, height: y + rowH + 22 };
}

export default function PatternSheet({ garment, instant = false }) {
  if (!garment) return null;
  const { placed, height } = layout(garment.pattern.panels);
  const line = "#a9f6ff";
  const accent = garment.accent;
  const draw = (i = 0) =>
    instant ? {} : { initial: { pathLength: 0 }, animate: { pathLength: 1 }, transition: { duration: 1, delay: 0.08 + i * 0.12, ease: "linear" } };

  return (
    <svg
      viewBox={`0 0 ${SHEET_W} ${height}`}
      className="pattern-sheet"
      preserveAspectRatio="xMidYMid meet"
      role="img"
      aria-label={`Pattern block: ${garment.pattern.panels.length} pieces`}
    >
      <defs>
        <pattern id="bp-grid" width="10" height="10" patternUnits="userSpaceOnUse">
          <path d="M10 0 L0 0 0 10" fill="none" stroke="#38f0ff" strokeOpacity="0.13" strokeWidth="0.4" />
        </pattern>
        <pattern id="bp-grid-lg" width="50" height="50" patternUnits="userSpaceOnUse">
          <path d="M50 0 L0 0 0 50" fill="none" stroke="#38f0ff" strokeOpacity="0.24" strokeWidth="0.55" />
        </pattern>
      </defs>

      <rect width={SHEET_W} height={height} fill="url(#bp-grid)" />
      <rect width={SHEET_W} height={height} fill="url(#bp-grid-lg)" />

      {placed.map((panel, i) => {
        const pts = scalePoints(panel.pts, panel.s);
        const local = pts.map(([px, py]) => [px - panel.b.minX * panel.s, py - panel.b.minY * panel.s]);
        const d = toPath(local);
        const allowance = toPath(expand(local, 5.5));
        return (
          <g key={panel.name + i} transform={`translate(${panel.x} ${panel.y})`}>
            <motion.path
              d={allowance}
              fill={accent}
              fillOpacity="0.07"
              stroke={accent}
              strokeOpacity="0.65"
              strokeWidth="0.7"
              strokeDasharray="5 4"
              {...(instant ? {} : { initial: { opacity: 0 }, animate: { opacity: 1 }, transition: { duration: 0.4, delay: 0.1 + i * 0.12 } })}
            />
            <motion.path d={d} fill="none" stroke={line} strokeWidth="1.15" strokeLinejoin="round" {...draw(i)} />
            {/* grain line */}
            <motion.g
              {...(instant ? { opacity: 0.7 } : { initial: { opacity: 0 }, animate: { opacity: 0.7 }, transition: { delay: 0.7 + i * 0.1 } })}
              stroke={line}
              strokeWidth="0.7"
            >
              <line x1={panel.w / 2} y1={panel.h * 0.16} x2={panel.w / 2} y2={panel.h * 0.84} />
              <path d={`M ${panel.w / 2} ${panel.h * 0.16} l -2.4 4 M ${panel.w / 2} ${panel.h * 0.16} l 2.4 4`} fill="none" />
              <path d={`M ${panel.w / 2} ${panel.h * 0.84} l -2.4 -4 M ${panel.w / 2} ${panel.h * 0.84} l 2.4 -4`} fill="none" />
            </motion.g>
            {[0.32, 0.7].map((t) => (
              <line key={t} x1={panel.w * 0.52} y1={panel.h * t} x2={panel.w * 0.52 + 5} y2={panel.h * t} stroke={line} strokeWidth="1.4" />
            ))}
            {panel.onFold && <line x1={-4} y1={0} x2={-4} y2={panel.h} stroke={accent} strokeOpacity="0.7" strokeWidth="0.7" strokeDasharray="4 3" />}
          </g>
        );
      })}
    </svg>
  );
}
