/**
 * Interface glyphs. The page carries no visible words, so every action is an icon:
 * back, reset, copy, copied, ledger, close, enlarge. Each one still has an accessible
 * name, which is what a screen reader (and the debug log) uses.
 */

const base = {
  viewBox: "0 0 24 24",
  fill: "none",
  stroke: "currentColor",
  strokeWidth: 1.4,
  strokeLinecap: "round",
  strokeLinejoin: "round",
  "aria-hidden": true,
  focusable: "false",
};

export const IconBack = (props) => (
  <svg {...base} {...props}>
    <path d="M15 5 L8 12 L15 19" />
    <path d="M8 12 H20" strokeOpacity="0.65" />
  </svg>
);

export const IconReset = (props) => (
  <svg {...base} {...props}>
    <path d="M20 12a8 8 0 1 1-3.2-6.4" />
    <path d="M20 3v5h-5" />
  </svg>
);

export const IconCopy = (props) => (
  <svg {...base} {...props}>
    <rect x="9" y="3" width="12" height="14" rx="2" />
    <path d="M15 21H5a2 2 0 0 1-2-2V8" />
    <path d="M13 7h4M13 10h4M13 13h2" strokeOpacity="0.7" />
  </svg>
);

export const IconCheck = (props) => (
  <svg {...base} {...props}>
    <path d="M4 13 L9.5 18.5 L20 6" strokeWidth="1.8" />
  </svg>
);

export const IconLedger = (props) => (
  <svg {...base} {...props}>
    <path d="M4 5h16M4 9.5h16M4 14h11M4 18.5h7" />
    <circle cx="18.5" cy="16.5" r="2.2" strokeOpacity="0.7" />
  </svg>
);

export const IconClose = (props) => (
  <svg viewBox="0 0 40 40" fill="none" stroke="currentColor" aria-hidden="true" focusable="false" {...props}>
    <circle cx="20" cy="20" r="17" strokeWidth="1.3" />
    <circle cx="20" cy="20" r="13" strokeWidth="0.6" strokeDasharray="2 3" strokeOpacity="0.8" />
    <path d="M13.5 13.5 L26.5 26.5 M26.5 13.5 L13.5 26.5" strokeWidth="1.5" strokeLinecap="round" />
  </svg>
);

export const IconZoom = (props) => (
  <svg {...base} {...props}>
    <path d="M9 4H4v5M15 4h5v5M15 20h5v-5M9 20H4v-5" />
    <circle cx="12" cy="12" r="3" strokeOpacity="0.6" />
  </svg>
);

/** Four strokes that read as "front" / "back" without a word: a solid and a broken half. */
export const IconSide = ({ side = "front", ...props }) => (
  <svg {...base} {...props}>
    <path d="M12 3v18" strokeOpacity="0.5" strokeDasharray={side === "back" ? "2 2" : "0"} />
    <path d={side === "front" ? "M8 7h8M7 12h10M8 17h8" : "M8 7h8M7 12h10M8 17h8"} strokeDasharray={side === "back" ? "1 2.5" : "0"} />
  </svg>
);

export default {
  IconBack,
  IconReset,
  IconCopy,
  IconCheck,
  IconLedger,
  IconClose,
  IconZoom,
};
