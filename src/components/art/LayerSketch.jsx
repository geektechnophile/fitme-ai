import { motion } from "framer-motion";

/**
 * The inner/outer pair. Inner layer: several thin sheets laid flat, the way a base
 * garment is cut. Outer layer: one heavy mantle with a folded collar catching light.
 */
export default function LayerSketch({ layer = "inner", accent = "#c9a227", ink = "#241b12", active = false }) {
  const inner = layer === "inner";
  const uid = `layer-${layer}`;

  return (
    <svg viewBox="0 0 180 200" className="sketch" role="img" aria-label={`${layer} layer study`}>
      <defs>
        <linearGradient id={`${uid}-fill`} x1="0" y1="0" x2="0.9" y2="1">
          <stop offset="0%" stopColor={accent} stopOpacity={inner ? 0.26 : 0.46} />
          <stop offset="100%" stopColor={ink} stopOpacity="0.34" />
        </linearGradient>
        <pattern id={`${uid}-hatch`} width="6" height="6" patternUnits="userSpaceOnUse" patternTransform="rotate(40)">
          <line x1="0" y1="0" x2="0" y2="6" stroke={ink} strokeWidth="0.5" strokeOpacity="0.2" />
        </pattern>
        <radialGradient id={`${uid}-shadow`} cx="0.5" cy="0.5" r="0.5">
          <stop offset="0%" stopColor={ink} stopOpacity="0.32" />
          <stop offset="100%" stopColor={ink} stopOpacity="0" />
        </radialGradient>
      </defs>

      <ellipse cx="90" cy="184" rx="62" ry="11" fill={`url(#${uid}-shadow)`} />

      {inner ? (
        <g>
          {[3, 2, 1].map((n) => (
            <motion.path
              key={n}
              d="M58 40 C68 33 78 30 90 30 C102 30 112 33 122 40 L150 74 L134 86 L124 80 L122 158 L58 158 L56 80 L46 86 L30 74 Z"
              transform={`translate(${n * 5} ${n * 6})`}
              fill={`url(#${uid}-fill)`}
              fillOpacity={n === 1 ? 1 : 0.5}
              stroke={ink}
              strokeOpacity={n === 1 ? 0.95 : 0.4}
              strokeWidth={n === 1 ? 1.5 : 0.9}
              initial={{ opacity: 0, y: -6 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.6, delay: n * 0.08 }}
            />
          ))}
          <g stroke={accent} strokeOpacity="0.6" strokeWidth="0.8" strokeDasharray="3 3">
            <line x1="60" y1="74" x2="120" y2="74" />
            <path d="M64 126 C80 134 100 134 116 126" fill="none" />
          </g>
          <text x="90" y="180" textAnchor="middle" fontSize="7" fontFamily="EB Garamond, serif" fill={accent} opacity="0.85" letterSpacing="1.4">
            3 SHEETS · SOFT
          </text>
        </g>
      ) : (
        <g>
          <motion.path
            d="M56 36 C70 26 110 26 124 36 L164 168 C140 182 116 188 90 188 C64 188 40 182 16 168 Z"
            fill={`url(#${uid}-fill)`}
            stroke={ink}
            strokeWidth="1.7"
            initial={{ pathLength: 0, opacity: 0.3 }}
            animate={{ pathLength: 1, opacity: 1 }}
            transition={{ duration: 1.3 }}
          />
          <path d="M62 44 C74 62 106 62 118 44" fill="none" stroke={ink} strokeWidth="1.5" />
          <path d="M62 44 C74 74 106 74 118 44" fill="none" stroke={accent} strokeOpacity="0.7" strokeWidth="1.1" />
          <path d="M56 36 C70 26 110 26 124 36 L126 46 C110 34 70 34 54 46 Z" fill={accent} fillOpacity="0.3" stroke={accent} strokeOpacity="0.7" strokeWidth="0.9" />
          <circle cx="90" cy="52" r="5.5" fill="none" stroke={accent} strokeWidth="1.6" />
          <line x1="90" y1="58" x2="90" y2="120" stroke={accent} strokeWidth="1.1" strokeOpacity="0.7" />
          <g stroke={ink} strokeOpacity="0.2" strokeWidth="0.7">
            {[70, 80, 100, 110].map((x) => (
              <line key={x} x1={x + 8} y1={110} x2={x} y2={170} />
            ))}
          </g>
          <text x="90" y="180" textAnchor="middle" fontSize="7" fontFamily="EB Garamond, serif" fill={accent} opacity="0.85" letterSpacing="1.4">
            1 SHELL · HEAVY
          </text>
        </g>
      )}

      {active && (
        <motion.rect
          x="12"
          y="18"
          width="156"
          height="164"
          rx="8"
          fill="none"
          stroke={accent}
          strokeWidth="1"
          strokeDasharray="5 6"
          animate={{ opacity: [0.35, 0.9, 0.35] }}
          transition={{ duration: 2.4, repeat: Infinity }}
        />
      )}
    </svg>
  );
}
