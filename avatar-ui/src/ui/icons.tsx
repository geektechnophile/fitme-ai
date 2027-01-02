/** Inline stroke icons (single luxury line set, currentColor).
 * Fashion-enterprise standard: one consistent 1.5-weight stroke on a 24 grid,
 * precise geometry, generous clearspace, minimal detail. Kept dependency-free;
 * sized by CSS (.fit-ic-svg / .nav-ic-svg). Glyphs draw on a transparent
 * ground (fill=none); the 3D bevel/depth is applied in CSS via layered
 * drop-shadows so it follows currentColor in every state. */

const PATHS: Record<string, string[]> = {
  library: [
    '<rect x="4.5" y="4.5" width="6" height="6" rx="1" />',
    '<rect x="13.5" y="4.5" width="6" height="6" rx="1" />',
    '<rect x="4.5" y="13.5" width="6" height="6" rx="1" />',
    '<rect x="13.5" y="13.5" width="6" height="6" rx="1" />',
  ],
  builder: [
    '<circle cx="10.5" cy="8" r="3.2" />',
    '<path d="M4 20c.9-3.4 3.3-5.2 6.5-5.2 1.2 0 2.3.3 3.3.8" />',
    '<path d="M17.5 14.5v6M14.5 17.5h6" />',
  ],
  fitting: [
    '<path d="M12 3.6a1.9 1.9 0 1 1 1.9 1.9c-.8.43-1.4.94-1.4 1.9" />',
    '<path d="M12 7.4 3.6 15a1.7 1.7 0 0 0 1.2 2.9h14.4a1.7 1.7 0 0 0 1.2-2.9L12 7.4z" />',
  ],
  pipeline: ['<path d="M3.5 12h3.8l2.2-5.2 4 10.4L15.8 12h4.7" />'],
  upgrade: [
    '<circle cx="12" cy="12" r="8.6" />',
    '<path d="M12 16.2V8.8M8.9 11.7 12 8.6l3.1 3.1" />',
  ],
  page: [
    '<rect x="6" y="3.5" width="12" height="17" rx="1.6" />',
    '<path d="M9 8.5h6M9 12h6M9 15.5h4" />',
  ],
  dock: [
    '<path d="M4.5 5h15v9.5H11L6.2 18.3v-3.8H4.5V5z" />',
    '<path d="M8 8.5h8M8 11.5h5" />',
  ],
  watch: [
    '<rect x="7" y="7" width="10" height="10" rx="3" />',
    '<path d="M9.8 3.8h4.4M9.8 20.2h4.4M12 9.8v2.5l1.8 1.2" />',
  ],
};

const FIT_PATHS: Record<string, string[]> = {
  female: [
    '<circle cx="12" cy="6.4" r="3" />',
    '<path d="M10 10.8h4l2.3 9.2H7.7L10 10.8z" />',
  ],
  male: [
    '<circle cx="12" cy="5.4" r="2.4" />',
    '<path d="M8.8 8.6h6.4l1.4 5.2-1.4 1.2v5h-2.4v-5.4h-1.6V20H8.8v-5l-1.4-1.2 1.4-5.2z" />',
  ],
  avatar: [
    '<circle cx="12" cy="7.8" r="3.1" />',
    '<path d="M5.2 20c.9-3.5 3.5-5.2 6.8-5.2s5.9 1.7 6.8 5.2" />',
    '<path d="M9.8 15c1.4.9 3 1.3 4.6 1.2" stroke-dasharray="1.6 1.4" />',
  ],
  palette: [
    '<path d="M12 3.8a8.2 8.2 0 1 0 0 16.4c1.1 0 1.9-.8 1.9-1.8 0-.7-.5-1-.5-1.6 0-.9.8-1.5 1.7-1.5h1.7a4.2 4.2 0 0 0 4.2-4.2c0-4-4-7.3-9-7.3z" />',
    '<circle cx="8.2" cy="9.7" r="0.95" fill="currentColor" stroke="none" />',
    '<circle cx="12" cy="7.7" r="0.95" fill="currentColor" stroke="none" />',
    '<circle cx="15.7" cy="10.3" r="0.95" fill="currentColor" stroke="none" />',
    '<circle cx="7.8" cy="13.7" r="0.95" fill="currentColor" stroke="none" />',
  ],
  user: [
    '<circle cx="12" cy="8" r="3.4" />',
    '<path d="M5 20c1-3.7 3.7-5.5 7-5.5s6 1.8 7 5.5" />',
  ],
  shirt: [
    '<path d="M9.2 4.2 3.8 6.8l1.7 3.6 2.3-.7v9.9h8.4v-9.9l2.3.7 1.7-3.6-5.4-2.6a2.9 2.9 0 0 1-5.6 0z" />',
  ],
  hanger: [
    '<path d="M12 3.6a1.9 1.9 0 1 1 1.9 1.9c-.8.43-1.4.94-1.4 1.9" />',
    '<path d="M12 7.4 3.6 15a1.7 1.7 0 0 0 1.2 2.9h14.4a1.7 1.7 0 0 0 1.2-2.9L12 7.4z" />',
  ],
  wear3d: [
    '<circle cx="12" cy="5.4" r="2.4" />',
    '<path d="M8.6 8.8h6.8l3 3-1.6 3.4-1.8-.8v6.2H9v-6.2l-1.8.8L5.6 11.8l3-3z" />',
    '<path d="M12 8.8v5.2M12 14l-2.2-3.1M12 14l2.2-3.2" />',
  ],
  walk: [
    '<circle cx="14.6" cy="4.3" r="1.9" />',
    '<path d="M13.4 7 11 11.2l2.9 1.4 2 4.4M11 11.2l-3.4 1.9.7 4.9M13.9 12.6l3 1.6 1.6 3.6M12.4 8.4 9.6 9.9l-2.9-.4M15.4 9l2.8 1.9" />',
    '<path d="M3.5 20.6h17" />',
  ],
  generate: [
    '<path d="m5 19 8.5-8.5" />',
    '<path d="M17.5 3.2l.9 2.5 2.5.9-2.5.9-.9 2.5-.9-2.5-2.5-.9 2.5-.9.9-2.5z" />',
    '<path d="M19.5 13.5l.6 1.7 1.7.6-1.7.6-.6 1.7-.6-1.7-1.7-.6 1.7-.6.6-1.7z" />',
    '<circle cx="9" cy="5.5" r=".9" fill="currentColor" stroke="none" />',
    '<circle cx="5.5" cy="10" r=".9" fill="currentColor" stroke="none" />',
  ],
  sun: [
    '<circle cx="12" cy="12" r="4" />',
    '<path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6 7 7M17 17l1.4 1.4M18.4 5.6 17 7M7 17l-1.4 1.4" />',
  ],
  moon: [
    '<path d="M20 13.6A8.4 8.4 0 1 1 10.4 4 6.7 6.7 0 0 0 20 13.6z" />',
  ],
  copy: [
    '<path d="M8 15.5v-8A1.5 1.5 0 0 1 9.5 6H18" />',
    '<rect x="9" y="9" width="10.5" height="10.5" rx="1.6" />',
  ],
  terminal: [
    '<path d="M5.5 7.5 9 10.8l-3.5 3.3M12.5 14.8H17.5" />',
  ],
  viewList: [
    '<path d="M9 6.5h11M9 12h11M9 17.5h11" />',
    '<rect x="4" y="5.2" width="2.4" height="2.4" rx="0.7" />',
    '<rect x="4" y="10.7" width="2.4" height="2.4" rx="0.7" />',
    '<rect x="4" y="16.2" width="2.4" height="2.4" rx="0.7" />',
  ],
  viewGrid: [
    '<rect x="4.2" y="4.2" width="6.3" height="6.3" rx="1" />',
    '<rect x="13.5" y="4.2" width="6.3" height="6.3" rx="1" />',
    '<rect x="4.2" y="13.5" width="6.3" height="6.3" rx="1" />',
    '<rect x="13.5" y="13.5" width="6.3" height="6.3" rx="1" />',
  ],
  viewTimeline: [
    '<path d="M3.5 12h17" />',
    '<circle cx="6.2" cy="12" r="2" />',
    '<circle cx="12" cy="12" r="2" />',
    '<circle cx="17.8" cy="12" r="2" />',
  ],
  viewCompact: [
    '<path d="M4 5.5h16M4 10h9M4 14.5h16M4 19h9" />',
  ],
  pattern2d: [
    '<rect x="4" y="4.5" width="10" height="15" rx="1.2" stroke-dasharray="2.6 2.2" />',
    '<path d="M9 7.5v8M7.7 13.7 9 15l1.3-1.3M17 7.5h2.5M17 11h2.5M17 14.5h2.5" />',
  ],
  fabric: [
    '<rect x="3.5" y="5.5" width="14" height="13" rx="1.5" />',
    '<path d="M8 5.5v13M12.5 5.5v13M3.5 9.8h14M3.5 14.2h14M14.2 5.5v3.3h3.3" />',
  ],
  view360: [
    '<path d="M3.5 12c2.4-3.6 5.3-5.4 8.5-5.4s6.1 1.8 8.5 5.4c-2.4 3.6-5.3 5.4-8.5 5.4S5.9 15.6 3.5 12z" />',
    '<circle cx="12" cy="12" r="2.6" />',
  ],
  trash: [
    '<path d="M4.5 6.5h15M9.8 6.5V5a1 1 0 0 1 1-1h2.4a1 1 0 0 1 1 1v1.5M6.8 6.5l.9 12.3a1.8 1.8 0 0 0 1.8 1.7h5a1.8 1.8 0 0 0 1.8-1.7l.9-12.3" />',
    '<path d="M10.2 10.5v6M13.8 10.5v6" />',
  ],
  clock: [
    '<circle cx="12" cy="12" r="8.2" />',
    '<path d="M12 7.8V12l2.8 1.8" />',
  ],
  viewChips: [
    '<rect x="3.5" y="9.5" width="7" height="5.5" rx="2.7" />',
    '<rect x="13.5" y="9.5" width="7" height="5.5" rx="2.7" />',
  ],
  outputs: [
    '<path d="M12 4v9.8m0 0-3.8-3.8M12 13.8l3.8-3.8" />',
    '<path d="M4.8 15.8v2.7a1.8 1.8 0 0 0 1.8 1.8h10.8a1.8 1.8 0 0 0 1.8-1.8v-2.7" />',
  ],
  close: [
    '<path d="M6.5 6.5l11 11M17.5 6.5l-11 11" />',
  ],
};

/** Stroke icons for the Avatar & Fit controls (sex, palettes, wear/walk,
 * generate). Same 24x24 currentColor language as NavIcon; sized by CSS. */
export function FitIcon({ name }: { name: string }) {
  const parts = FIT_PATHS[name] ?? ['<circle cx="12" cy="12" r="4" />'];
  return (
    <svg className="fit-ic-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"
      dangerouslySetInnerHTML={{ __html: parts.join('') }} />
  );
}

export function NavIcon({ name }: { name: string }) {
  const parts = PATHS[name] ?? ['<circle cx="12" cy="12" r="4" />'];
  return (
    <svg className="nav-ic-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"
      dangerouslySetInnerHTML={{ __html: parts.join('') }} />
  );
}
