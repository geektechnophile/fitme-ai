import { motion } from "framer-motion";

/**
 * The drafting sheet: every panel laid out at 1:10, packed in rows the way a cutter
 * spreads them on paper. Panels are plain polygons - the point is legible geometry,
 * not a solved block, so the sheet stays honest about being a sketch.
 */

const SHEET_W = 300;

function bounds(pts) {
  const xs = pts.map((p) => p[0]);
  const ys = pts.map((p) => p[1]);
  const minX = Math.min(...xs);
  const minY = Math.min(...ys);
  return { minX, minY, w: Math.max(...xs) - minX, h: Math.max(...ys) - minY };
}

function scalePoints(pts, s) {
  return pts.map(([x, y]) => [x * s, y * s]);
}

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
  const gap = 26;
  let x = 14;
  let y = 26;
  let rowH = 0;
  const placed = panels.map((panel) => {
    const b = bounds(panel.pts);
    const maxSide = Math.max(b.w, b.h);
    const s = Math.min(1.15, 108 / maxSide);
    const w = b.w * s;
    const h = b.h * s;
    if (x + w > SHEET_W - 10) {
      x = 14;
      y += rowH + gap;
      rowH = 0;
    }
    const item = { ...panel, b, s, x, y, w, h };
    x += w + 22;
    rowH = Math.max(rowH, h + 20);
    return item;
  });
  return { placed, height: y + rowH + 34 };
}

export default function PatternSheet({ garment, compact = false, instant = false }) {
  if (!garment) return null;
  const { placed, height } = layout(garment.pattern.panels);
  const ink = garment.ink;
  const accent = garment.accent;
  const totalCuts = garment.pattern.panels.reduce((n, p) => n + p.count, 0);

  return (
    <svg
      viewBox={`0 0 ${SHEET_W} ${height}`}
      className="pattern-sheet"
      role="img"
      aria-label={`Pattern sheet for ${garment.name}: ${garment.pattern.panels.length} pieces`}
    >
      <defs>
        <pattern id="blueprint-grid" width="10" height="10" patternUnits="userSpaceOnUse">
          <path d="M10 0 L0 0 0 10" fill="none" stroke={accent} strokeOpacity="0.14" strokeWidth="0.4" />
        </pattern>
        <pattern id="blueprint-grid-lg" width="50" height="50" patternUnits="userSpaceOnUse">
          <path d="M50 0 L0 0 0 50" fill="none" stroke={accent} strokeOpacity="0.24" strokeWidth="0.55" />
        </pattern>
      </defs>

      <rect width={SHEET_W} height={height} fill="url(#blueprint-grid)" />
      <rect width={SHEET_W} height={height} fill="url(#blueprint-grid-lg)" />

      {/* title block */}
      <g fontFamily="EB Garamond, serif">
        <text x="14" y="14" fontSize="7.6" fill={ink} opacity="0.85" letterSpacing="1.4">
          {garment.name.toUpperCase()}
        </text>
        <text x={SHEET_W - 14} y="14" textAnchor="end" fontSize="6.4" fill={accent} opacity="0.9" letterSpacing="1">
          {`1:10 · ${totalCuts} CUT PARTS`}
        </text>
      </g>

      {placed.map((panel, i) => {
        const pts = scalePoints(panel.pts, panel.s);
        const local = pts.map(([px, py]) => [px - panel.b.minX * panel.s, py - panel.b.minY * panel.s]);
        const d = toPath(local);
        const allowance = toPath(expand(local, 5.5));
        return (
          <g key={panel.name + i} transform={`translate(${panel.x} ${panel.y})`}>
            {/* the seam allowance, offset outside the stitching line */}
            <motion.path
              d={allowance}
              fill={accent}
              fillOpacity="0.07"
              stroke={accent}
              strokeOpacity="0.55"
              strokeWidth="0.7"
              strokeDasharray="5 4"
              {...(instant ? {} : { initial: { opacity: 0 }, animate: { opacity: 1 }, transition: { duration: 0.5, delay: 0.1 + i * 0.14 } })}
            />
            <motion.path
              d={d}
              fill="none"
              stroke={ink}
              strokeWidth="1.15"
              strokeLinejoin="round"
              {...(instant ? {} : { initial: { pathLength: 0 }, animate: { pathLength: 1 }, transition: { duration: 1.1, delay: 0.1 + i * 0.14, ease: "easeInOut" } })}
            />
            {/* grain line */}
            <motion.g
              {...(instant ? { opacity: 0.75 } : { initial: { opacity: 0 }, animate: { opacity: 0.75 }, transition: { delay: 0.8 + i * 0.1 } })}
              stroke={ink}
              strokeWidth="0.7"
            >
              <line x1={panel.w / 2} y1={panel.h * 0.16} x2={panel.w / 2} y2={panel.h * 0.84} />
              <path d={`M ${panel.w / 2} ${panel.h * 0.16} l -2.4 4 M ${panel.w / 2} ${panel.h * 0.16} l 2.4 4`} fill="none" />
              <path d={`M ${panel.w / 2} ${panel.h * 0.84} l -2.4 -4 M ${panel.w / 2} ${panel.h * 0.84} l 2.4 -4`} fill="none" />
            </motion.g>
            {/* notches */}
            {[0.32, 0.7].map((t) => (
              <line
                key={t}
                x1={panel.w * 0.52}
                y1={panel.h * t}
                x2={panel.w * 0.52 + 5}
                y2={panel.h * t}
                stroke={ink}
                strokeWidth="1.6"
              />
            ))}
            {panel.onFold && (
              <g stroke={ink} strokeOpacity="0.45" strokeWidth="0.7" strokeDasharray="4 3">
                <line x1={-4} y1={0} x2={-4} y2={panel.h} />
                <text
                  x={-6.5}
                  y={panel.h * 0.5}
                  fontSize="4.6"
                  fill={ink}
                  fillOpacity="0.7"
                  textAnchor="middle"
                  transform={`rotate(-90 ${-6.5} ${panel.h * 0.5})`}
                  fontFamily="EB Garamond, serif"
                  stroke="none"
                >
                  FOLD
                </text>
              </g>
            )}
            <text x={panel.w / 2} y={panel.h + 9} textAnchor="middle" fontSize="5.4" fill={ink} fillOpacity="0.8" fontFamily="EB Garamond, serif" letterSpacing="0.8">
              {`${panel.label}${panel.count > 1 ? ` ×${panel.count}` : ""}`}
            </text>
            <text x={panel.w / 2} y={panel.h + 16} textAnchor="middle" fontSize="4.6" fill={accent} fillOpacity="0.9" fontFamily="EB Garamond, serif">
              {`${Math.round(panel.b.w)} × ${Math.round(panel.b.h)} cm`}
            </text>
          </g>
        );
      })}

      {!compact && (
        <g fontFamily="EB Garamond, serif" fill={ink} fillOpacity="0.65">
          <line x1="14" y1={height - 18} x2={SHEET_W - 14} y2={height - 18} stroke={accent} strokeOpacity="0.3" strokeWidth="0.6" />
          <text x="14" y={height - 8} fontSize="5.6" letterSpacing="0.8">
            {`LOOMSPIRE ATELIER · ${garment.house.toUpperCase()} · ${garment.fabric.toUpperCase()}`}
          </text>
          <text x={SHEET_W - 14} y={height - 8} textAnchor="end" fontSize="5.6" letterSpacing="0.8" fill={accent}>
            SEAM 1.0 CM · DEV 0.2 CM
          </text>
        </g>
      )}
    </svg>
  );
}
