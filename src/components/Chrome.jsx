import { motion } from "framer-motion";

/* --------------------------------------------------------------- ornaments */

export function Ornament({ accent = "var(--gold)", flip = false }) {
  return (
    <svg className={`ornament${flip ? " flip" : ""}`} viewBox="0 0 240 12" aria-hidden="true">
      <line x1="0" y1="6" x2="96" y2="6" stroke={accent} strokeWidth="0.8" strokeOpacity="0.55" />
      <line x1="144" y1="6" x2="240" y2="6" stroke={accent} strokeWidth="0.8" strokeOpacity="0.55" />
      <path d="M104 6 L112 1.5 L120 6 L112 10.5 Z" fill="none" stroke={accent} strokeWidth="0.9" />
      <circle cx="120" cy="6" r="1.6" fill={accent} />
      <path d="M132 6 L138 3.5 L144 6 L138 8.5 Z" fill="none" stroke={accent} strokeWidth="0.7" />
      <path d="M96 6 L100 3 L104 6 L100 9 Z" fill="none" stroke={accent} strokeWidth="0.7" />
    </svg>
  );
}

export function Crest({ size = 68 }) {
  return (
    <svg className="crest" width={size} height={size} viewBox="0 0 80 80" aria-hidden="true">
      <defs>
        <linearGradient id="crest-gold" x1="0" y1="0" x2="1" y2="1">
          <stop offset="0%" stopColor="#f4dfa0" />
          <stop offset="45%" stopColor="#c9a227" />
          <stop offset="100%" stopColor="#7c5e13" />
        </linearGradient>
      </defs>
      <circle cx="40" cy="40" r="34" fill="none" stroke="url(#crest-gold)" strokeWidth="1" strokeOpacity="0.8" />
      <circle cx="40" cy="40" r="29" fill="none" stroke="url(#crest-gold)" strokeWidth="0.5" strokeDasharray="2 4" strokeOpacity="0.7" />
      <motion.path
        d="M40 14 L52 40 L40 66 L28 40 Z"
        fill="none"
        stroke="url(#crest-gold)"
        strokeWidth="1.2"
        initial={{ pathLength: 0 }}
        animate={{ pathLength: 1 }}
        transition={{ duration: 2, ease: "easeInOut" }}
      />
      <motion.path
        d="M18 40 C26 30 34 34 40 40 C46 46 54 50 62 40"
        fill="none"
        stroke="url(#crest-gold)"
        strokeWidth="0.9"
        strokeOpacity="0.85"
        initial={{ pathLength: 0 }}
        animate={{ pathLength: 1 }}
        transition={{ duration: 2.4, delay: 0.3, ease: "easeInOut" }}
      />
      <motion.circle
        cx="40"
        cy="40"
        r="4"
        fill="url(#crest-gold)"
        animate={{ opacity: [0.55, 1, 0.55], scale: [1, 1.18, 1] }}
        transition={{ duration: 3.6, repeat: Infinity, ease: "easeInOut" }}
      />
      {[0, 90, 180, 270].map((deg) => (
        <line key={deg} x1="40" y1="2" x2="40" y2="8" stroke="url(#crest-gold)" strokeWidth="1" transform={`rotate(${deg} 40 40)`} />
      ))}
    </svg>
  );
}

/* ------------------------------------------------------------------- trail */

/**
 * Progress as four sealed pips: no numerals, no captions. Completed pips are buttons,
 * the current one carries the travelling underline.
 */
export function StepTrail({ steps, current, onJump }) {
  return (
    <ol className="trail" aria-label="Progress">
      {steps.map((s) => {
        const done = s.n < current;
        const active = s.n === current;
        return (
          <li key={s.n} className={`trail-item${active ? " is-active" : ""}${done ? " is-done" : ""}`}>
            <button
              type="button"
              onClick={() => done && onJump(s.n)}
              disabled={!done}
              aria-current={active ? "step" : undefined}
              aria-label={`Step ${s.n} of ${steps.length}`}
              title={`Step ${s.n}`}
            >
              <span className="trail-sigil" aria-hidden="true">
                <i />
              </span>
            </button>
            {active && <motion.span className="trail-underline" layoutId="trail-underline" transition={{ type: "spring", stiffness: 320, damping: 30 }} />}
          </li>
        );
      })}
    </ol>
  );
}

/* ---------------------------------------------------------------- step shell */

export function StepFrame({ step, label, children, onBack, aside }) {
  return (
    <motion.section
      className="step"
      aria-label={label}
      initial={{ opacity: 0, y: 34, filter: "blur(6px)" }}
      animate={{ opacity: 1, y: 0, filter: "blur(0px)" }}
      exit={{ opacity: 0, y: -26, filter: "blur(8px)" }}
      transition={{ duration: 0.5, ease: [0.22, 0.7, 0.2, 1] }}
    >
      <div className="step-head">
        <span className="step-sigil" aria-hidden="true">
          <i />
        </span>
        <div className="step-aside">
          {aside}
          {onBack && (
            <button type="button" className="icon-btn" onClick={onBack} aria-label="Back" title="Back">
              <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.4" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                <path d="M15 5 L8 12 L15 19" />
                <path d="M8 12 H20" strokeOpacity="0.65" />
              </svg>
            </button>
          )}
        </div>
      </div>
      <Ornament />
      <div className="step-body">{children}</div>
    </motion.section>
  );
}

export const stepMotion = {
  item: {
    hidden: { opacity: 0, y: 24, scale: 0.97 },
    show: (i = 0) => ({
      opacity: 1,
      y: 0,
      scale: 1,
      transition: { type: "spring", stiffness: 190, damping: 22, delay: 0.05 + i * 0.055 },
    }),
  },
};
