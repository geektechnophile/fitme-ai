import { motion } from "framer-motion";

/**
 * A garment drawn twice: front and back. Same silhouette, different construction -
 * the placket and buttons live on the front, the yoke seam and centre-back line on
 * the back. That difference is what a cutter actually needs, so the sketch shows it
 * rather than mirroring one drawing.
 *
 * The drawing is schematic, but it is not fixed: `fit` stretches it by the garment's own
 * length and swing, so a cropped jacket and a floor-length robe are not the same picture at
 * two sizes. `sketchFit(garment)` turns measurements into those two numbers once, for the
 * board and for anything that wants to draw the same garment.
 */

/** The length each block is drawn at, in centimetres — 1.00 on the sketch. */
export const SKETCH_REF_LENGTH = {
  tee: 66,
  shirt: 76,
  coat: 109,
  robe: 118,
  dress: 101,
  skirt: 69,
  trousers: 99,
  shorts: 49,
  vest: 66,
  jumpsuit: 136,
  hoodie: 68,
  cape: 87,
};

const clamp = (value, lo, hi) => Math.min(hi, Math.max(lo, value));

/** Measurements → how far to stretch the drawing, vertically (length) and across (swing). */
export function sketchFit(garment) {
  const ref = SKETCH_REF_LENGTH[garment?.kind] || 90;
  const m = garment?.measurements;
  const stretch = clamp((m?.length_cm ?? ref) / ref, 0.75, 1.28);
  const sweepRatio = m && m.bust_cm ? m.hem_cm / m.bust_cm : 1.1;
  const swing = clamp(sweepRatio / 1.1, 0.92, 1.16);
  return { stretch: Number(stretch.toFixed(3)), swing: Number(swing.toFixed(3)) };
}

/* ------------------------------------------------------------------ bodies */

function paths(kind) {
  switch (kind) {
    case "shirt":
      return {
        body:
          "M56 52 C64 46 78 44 100 44 C122 44 136 46 144 52 L170 88 L152 100 L140 96 L138 196 L62 196 L60 96 L48 100 L30 88 Z",
        neck: "M80 46 C88 66 112 66 120 46",
        hem: 196,
      };
    case "robe":
      return {
        body:
          "M58 50 C68 43 82 41 100 41 C118 41 132 43 142 50 L172 96 L150 108 L140 100 L156 218 L44 218 L60 100 L50 108 L28 96 Z",
        neck: "M78 44 C88 70 112 70 122 44",
        hem: 218,
      };
    case "dress":
      return {
        body:
          "M62 48 C72 43 84 41 100 41 C116 41 128 43 138 48 L156 84 L140 94 L130 88 L124 118 C150 150 166 190 170 224 L30 224 C34 190 50 150 76 118 L70 88 L60 94 L44 84 Z",
        neck: "M82 44 C90 62 110 62 118 44",
        hem: 224,
      };
    case "skirt":
      return {
        body: "M66 66 L134 66 L134 84 L164 214 L36 214 L66 84 Z",
        neck: "M66 66 L134 66",
        hem: 214,
      };
    case "trousers":
      return {
        body: "M62 52 L138 52 L142 112 L134 232 L106 232 L100 132 L94 232 L66 232 L58 112 Z",
        neck: "M62 52 L138 52",
        hem: 232,
      };
    case "shorts":
      return {
        body: "M62 52 L138 52 L142 106 L136 174 L106 174 L100 118 L94 174 L64 174 L58 106 Z",
        neck: "M62 52 L138 52",
        hem: 174,
      };
    case "coat":
      return {
        body:
          "M58 50 C68 42 82 40 100 40 C118 40 132 42 142 50 L174 100 L152 114 L142 106 L148 222 L52 222 L58 106 L48 114 L26 100 Z",
        neck: "M80 44 C88 70 112 70 120 44",
        hem: 222,
      };
    case "cape":
      return {
        body: "M66 46 C80 38 120 38 134 46 L176 214 C150 226 122 232 100 232 C78 232 50 226 24 214 Z",
        neck: "M80 44 C88 62 112 62 120 44",
        hem: 232,
      };
    case "vest":
      return {
        body: "M62 50 C72 44 84 42 100 42 C116 42 128 44 138 50 L142 88 L136 96 L136 182 L64 182 L64 96 L58 88 Z",
        neck: "M82 44 L100 92 L118 44",
        hem: 182,
      };
    case "jumpsuit":
      return {
        body:
          "M60 50 C70 44 84 42 100 42 C116 42 130 44 140 50 L146 104 L134 110 L138 232 L108 232 L100 132 L92 232 L62 232 L66 110 L54 104 Z",
        neck: "M82 44 C90 64 110 64 118 44",
        hem: 232,
      };
    case "hoodie":
      return {
        body:
          "M58 54 C68 46 82 44 100 44 C118 44 132 46 142 54 L168 92 L150 104 L140 98 L138 198 L62 198 L60 98 L50 104 L32 92 Z",
        neck: "M76 48 C86 74 114 74 124 48",
        hem: 198,
      };
    case "tee":
    default:
      return {
        body:
          "M56 52 C66 45 80 43 100 43 C120 43 134 45 144 52 L168 86 L150 98 L140 94 L136 190 L64 190 L60 94 L50 98 L32 86 Z",
        neck: "M80 46 C88 66 112 66 120 46",
        hem: 190,
      };
  }
}

/* ---------------------------------------------------------------- details */

function Details({ kind, side, accent, ink }) {
  const front = side === "front";
  const thin = { stroke: ink, strokeOpacity: 0.75, strokeWidth: 0.9, fill: "none" };
  const seam = { stroke: accent, strokeOpacity: 0.55, strokeWidth: 0.8, fill: "none", strokeDasharray: "3 3" };
  const button = (x, y) => <circle key={`${x}-${y}`} cx={x} cy={y} r="1.9" fill={accent} opacity="0.9" />;

  switch (kind) {
    case "shirt":
      return front ? (
        <g>
          <path d="M84 46 L100 78 L116 46" {...thin} />
          <line x1="100" y1="78" x2="100" y2="192" {...thin} />
          {[90, 104, 118, 132, 146, 160].map((y) => button(104, y))}
          <path d="M60 96 C76 104 124 104 140 96" {...seam} />
          <path d="M110 120 L130 120 L130 140" {...thin} />
        </g>
      ) : (
        <g>
          <path d="M62 78 C82 92 118 92 138 78" {...thin} />
          <line x1="100" y1="86" x2="100" y2="192" {...thin} />
          <line x1="72" y1="106" x2="72" y2="188" {...seam} />
          <line x1="128" y1="106" x2="128" y2="188" {...seam} />
        </g>
      );

    case "robe":
      return front ? (
        <g>
          <path d="M78 46 C96 84 120 96 140 100" {...thin} />
          <path d="M64 60 C84 96 96 140 90 214" {...thin} />
          <rect x="58" y="130" width="84" height="16" rx="5" fill={accent} opacity="0.28" stroke={accent} strokeOpacity="0.7" strokeWidth="0.8" />
          {[92, 106, 120].map((x) => button(x, 200))}
        </g>
      ) : (
        <g>
          <line x1="100" y1="48" x2="100" y2="214" {...thin} />
          <path d="M70 80 C86 92 114 92 130 80" {...seam} />
        </g>
      );

    case "dress":
      return front ? (
        <g>
          <path d="M76 118 C100 132 124 118 130 96" {...seam} />
          <line x1="100" y1="60" x2="100" y2="116" {...thin} />
          {[76, 96, 116, 136, 156, 176, 196].map((y, i) => (
            <line key={y} x1={100 - 14 - i * 5} y1={y} x2={100 + 14 + i * 5} y2={y} stroke={accent} strokeOpacity="0.22" strokeWidth="0.7" />
          ))}
        </g>
      ) : (
        <g>
          <line x1="100" y1="46" x2="100" y2="120" {...thin} />
          <path d="M70 74 C86 88 114 88 130 74" {...seam} />
          {[150, 176, 202].map((y, i) => (
            <line key={y} x1={92 - i * 10} y1={y} x2={108 + i * 10} y2={y} stroke={accent} strokeOpacity="0.2" strokeWidth="0.7" />
          ))}
        </g>
      );

    case "skirt":
      return front ? (
        <g>
          <rect x="66" y="66" width="68" height="16" fill={accent} opacity="0.25" stroke={accent} strokeOpacity="0.6" strokeWidth="0.8" />
          {[84, 106, 128, 150, 172, 194].map((y, i) => (
            <line key={y} x1={62 - i * 4} y1={y} x2={138 + i * 4} y2={y} stroke={ink} strokeOpacity="0.18" strokeWidth="0.7" />
          ))}
        </g>
      ) : (
        <g>
          <line x1="100" y1="70" x2="100" y2="210" {...thin} />
          <path d="M66 92 C86 100 114 100 134 92" {...seam} />
          {[120, 152, 184].map((y, i) => (
            <line key={y} x1={58 - i * 10} y1={y} x2={142 + i * 10} y2={y} stroke={ink} strokeOpacity="0.18" strokeWidth="0.7" />
          ))}
        </g>
      );

    case "trousers":
    case "shorts":
      return front ? (
        <g>
          <rect x="62" y="52" width="76" height="18" fill={accent} opacity="0.25" stroke={accent} strokeOpacity="0.6" strokeWidth="0.8" />
          <path d="M62 96 C80 108 120 108 138 96" {...seam} />
          <line x1="100" y1="70" x2="100" y2="126" {...thin} />
          <circle cx="100" cy="72" r="2.2" fill={accent} />
        </g>
      ) : (
        <g>
          <path d="M62 74 C82 84 118 84 138 74" {...thin} />
          <line x1="100" y1="70" x2="100" y2="120" {...thin} />
          <path d="M70 120 C80 140 80 160 72 180" {...seam} />
          <path d="M130 120 C120 140 120 160 128 180" {...seam} />
        </g>
      );

    case "coat":
      return front ? (
        <g>
          <path d="M84 46 L100 92 L60 78 L68 130" {...thin} />
          <path d="M116 46 L100 92 L140 78 L132 130" {...thin} />
          <line x1="100" y1="92" x2="100" y2="218" {...thin} />
          <rect x="52" y="132" width="96" height="18" rx="4" fill={accent} opacity="0.3" stroke={accent} strokeOpacity="0.7" strokeWidth="0.8" />
          {[104, 118, 132, 146, 160, 174, 190].map((y) => button(104, y))}
        </g>
      ) : (
        <g>
          <path d="M64 80 C84 96 116 96 136 80" {...thin} />
          <line x1="100" y1="52" x2="100" y2="218" {...thin} />
          <line x1="100" y1="180" x2="100" y2="218" stroke={accent} strokeWidth="1.6" strokeOpacity="0.6" />
          <path d="M60 130 C80 140 120 140 140 130" {...seam} />
        </g>
      );

    case "cape":
      return front ? (
        <g>
          <path d="M80 44 C88 64 112 64 120 44" {...thin} />
          <circle cx="100" cy="52" r="5" fill="none" stroke={accent} strokeWidth="1.6" />
          <line x1="100" y1="57" x2="100" y2="120" stroke={accent} strokeWidth="1" strokeOpacity="0.6" />
          <path d="M60 96 C80 108 120 108 140 96" {...seam} />
          {[70, 90, 110, 130].map((x) => (
            <line key={x} x1={x + 6} y1={150} x2={x + 2} y2={200} stroke={ink} strokeOpacity="0.2" strokeWidth="0.7" />
          ))}
        </g>
      ) : (
        <g>
          <path d="M72 46 C84 80 116 80 128 46" fill={accent} fillOpacity="0.22" stroke={accent} strokeOpacity="0.6" strokeWidth="0.9" />
          <line x1="100" y1="44" x2="100" y2="228" {...thin} />
          <path d="M52 130 C76 140 124 140 148 130" {...seam} />
        </g>
      );

    case "vest":
      return front ? (
        <g>
          <path d="M82 44 L100 92 L118 44" {...thin} />
          <line x1="100" y1="92" x2="100" y2="178" {...thin} />
          {[108, 124, 140, 156].map((y) => button(104, y))}
          <path d="M64 100 L64 176" {...seam} />
          <path d="M136 100 L136 176" {...seam} />
        </g>
      ) : (
        <g>
          <line x1="100" y1="46" x2="100" y2="178" {...thin} />
          <path d="M66 84 C84 96 116 96 134 84" {...seam} />
          <rect x="76" y="120" width="48" height="14" fill={accent} opacity="0.3" stroke={accent} strokeOpacity="0.6" strokeWidth="0.8" />
        </g>
      );

    case "jumpsuit":
      return front ? (
        <g>
          <line x1="100" y1="48" x2="100" y2="128" {...thin} />
          {[70, 86, 102, 118].map((y) => button(104, y))}
          <rect x="58" y="104" width="84" height="14" rx="4" fill={accent} opacity="0.28" stroke={accent} strokeOpacity="0.6" strokeWidth="0.8" />
          <path d="M64 130 L70 128" {...thin} />
        </g>
      ) : (
        <g>
          <line x1="100" y1="48" x2="100" y2="128" {...thin} />
          <path d="M68 80 C86 92 114 92 132 80" {...seam} />
          <path d="M72 130 C82 160 70 200 64 228" {...seam} />
        </g>
      );

    case "hoodie":
      return front ? (
        <g>
          <path d="M76 50 C84 84 116 84 124 50" {...thin} />
          <path d="M76 66 L74 104" stroke={accent} strokeWidth="1.4" />
          <path d="M124 66 L126 104" stroke={accent} strokeWidth="1.4" />
          <path d="M74 146 L126 146 L126 186 L74 186 Z" {...thin} />
          <path d="M74 146 L82 158" {...thin} />
        </g>
      ) : (
        <g>
          <path d="M70 52 C82 96 118 96 130 52" fill={accent} fillOpacity="0.2" stroke={accent} strokeOpacity="0.6" strokeWidth="0.9" />
          <line x1="100" y1="60" x2="100" y2="194" {...thin} />
        </g>
      );

    case "tee":
    default:
      return front ? (
        <g>
          <path d="M80 46 C88 66 112 66 120 46" {...thin} />
          <path d="M60 96 C76 104 124 104 140 96" {...seam} />
          <circle cx="100" cy="112" r="9" fill="none" stroke={accent} strokeOpacity="0.55" strokeWidth="0.9" strokeDasharray="2 3" />
        </g>
      ) : (
        <g>
          <path d="M62 76 C82 88 118 88 138 76" {...thin} />
          <line x1="100" y1="84" x2="100" y2="186" {...seam} />
        </g>
      );
  }
}

export default function GarmentSketch({
  kind = "tee",
  side = "front",
  accent = "#c9a227",
  ink = "#241b12",
  ghost = true,
  animate = true,
  fit = null,
}) {
  const { body, neck, hem } = paths(kind);
  // the four edges of the drawing after the fit is applied, so nothing is ever clipped
  const sy = fit?.stretch ?? 1;
  const sx = fit?.swing ?? 1;
  const pivot = { x: 100, y: 46 };
  const left = pivot.x + (0 - pivot.x) * sx;
  const top = pivot.y + (0 - pivot.y) * sy;
  const viewBox = `${left.toFixed(1)} ${top.toFixed(1)} ${(200 * sx).toFixed(1)} ${(272 * sy).toFixed(1)}`;
  const frame = `translate(${pivot.x} ${pivot.y}) scale(${sx} ${sy}) translate(${-pivot.x} ${-pivot.y})`;
  // A back neckline is a shallow curve where the front has a V, placket or scoop.
  const neckline = side === "front" ? neck : "M78 46 C88 58 112 58 122 46";
  const uid = `g-${kind}-${side}`;
  const draw = animate
    ? { initial: { pathLength: 0, opacity: 0.2 }, animate: { pathLength: 1, opacity: 1 } }
    : {};

  return (
    <svg viewBox={viewBox} className="sketch garment" role="img" aria-label={`${kind} ${side}`} data-side={side}>
      <defs>
        <linearGradient id={`${uid}-fill`} x1="0.1" y1="0" x2="0.95" y2="1">
          <stop offset="0%" stopColor={accent} stopOpacity="0.42" />
          <stop offset="45%" stopColor={accent} stopOpacity="0.2" />
          <stop offset="100%" stopColor={ink} stopOpacity="0.35" />
        </linearGradient>
        <pattern id={`${uid}-hatch`} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(34)">
          <line x1="0" y1="0" x2="0" y2="6" stroke={ink} strokeWidth="0.5" strokeOpacity="0.22" />
        </pattern>
        <clipPath id={`${uid}-clip`}>
          <path d={body} />
        </clipPath>
        <radialGradient id={`${uid}-shadow`} cx="0.5" cy="0.5" r="0.5">
          <stop offset="0%" stopColor={ink} stopOpacity="0.34" />
          <stop offset="100%" stopColor={ink} stopOpacity="0" />
        </radialGradient>
      </defs>

      <g transform={frame}>
      <ellipse cx="100" cy={hem + 10} rx="70" ry="11" fill={`url(#${uid}-shadow)`} />

      {ghost && (
        <g stroke={ink} strokeOpacity="0.34" strokeWidth="1" fill="none">
          {/* hanger: hook, bar and a faint shoulder ghost, so the garment hangs from something */}
          <path d="M100 8 C100 2 108 2 108 8 C108 13 101 14 100 20" />
          <path d="M100 20 L64 40 M100 20 L136 40" strokeOpacity="0.24" />
          <path d="M60 46 C72 38 88 35 100 35 C112 35 128 38 140 46" strokeOpacity="0.16" strokeDasharray="2 4" />
        </g>
      )}

      <g transform="rotate(-1.1 100 120)">
        <motion.path d={body} fill={`url(#${uid}-fill)`} stroke={ink} strokeWidth="1.6" strokeLinejoin="round" {...draw} transition={{ duration: 1.4, ease: [0.25, 0.8, 0.25, 1] }} />
        <g clipPath={`url(#${uid}-clip)`}>
          <rect x="104" y="20" width="90" height="240" fill={`url(#${uid}-hatch)`} />
          <rect x="30" y="20" width="70" height="240" fill="#f8efdc" opacity="0.28" />
        </g>
        <path d={neckline} fill="none" stroke={ink} strokeWidth="1.5" strokeOpacity="0.9" />
        <Details kind={kind} side={side} accent={accent} ink={ink} />
        <path d={body} fill="none" stroke={accent} strokeWidth="0.9" strokeOpacity="0.5" transform="translate(1.4,-1)" />
      </g>
      </g>

    </svg>
  );
}
