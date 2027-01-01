/** Inline stroke icons for the shell nav (single set, currentColor).
 * Kept dependency-free: 24x24 grid, round caps, sized by CSS (.nav-ic-svg). */

const PATHS: Record<string, string[]> = {
  library: [
    '<rect x="4" y="4" width="7" height="7" rx="2" />',
    '<rect x="13" y="4" width="7" height="7" rx="2" />',
    '<rect x="4" y="13" width="7" height="7" rx="2" />',
    '<rect x="13" y="13" width="7" height="7" rx="2" />',
  ],
  builder: [
    '<circle cx="10" cy="8" r="3.5" />',
    '<path d="M3.5 20c1.3-3.8 3.7-5.7 6.5-5.7 1.7 0 3.2.7 4.4 2" />',
    '<path d="M18.5 13.5v6M15.5 16.5h6" />',
  ],
  fitting: [
    '<path d="M12 4.8a1.9 1.9 0 1 1 1.9 1.9c-.8.4-1.9 1.1-1.9 2.3" />',
    '<path d="M12 9.5 3.5 19h17L12 9.5z" />',
  ],
  pipeline: ['<path d="M3 12h4l2.5-6.5 4 13L16 12h5" />'],
  upgrade: [
    '<circle cx="12" cy="12" r="8.5" />',
    '<path d="M12 16.5v-8M8.5 11.5 12 8l3.5 3.5" />',
  ],
  page: [
    '<rect x="4" y="4" width="16" height="16" rx="2.5" />',
    '<path d="M4 9.5h16M9.5 9.5V20" />',
  ],
  dock: [
    '<path d="M5 4.5h14a1.5 1.5 0 0 1 1.5 1.5v9a1.5 1.5 0 0 1-1.5 1.5H10l-5.5 4v-14A1.5 1.5 0 0 1 5 4.5z" />',
    '<path d="M8.5 9h7M8.5 12h4.5" />',
  ],
  watch: [
    '<rect x="7" y="7" width="10" height="10" rx="3.2" />',
    '<path d="M9.5 3.8h5M9.5 20.2h5M12 10v2.6l1.9 1.3" />',
  ],
};

const FIT_PATHS: Record<string, string[]> = {
  female: [
    '<circle cx="12" cy="7.5" r="4.2" />',
    '<path d="M12 11.7v8M8.7 16.3h6.6" />',
  ],
  male: [
    '<circle cx="10" cy="14" r="4.2" />',
    '<path d="M13.1 10.9 17.8 6.2M14.2 6.2h3.6v3.6" />',
  ],
  palette: [
    '<path d="M12 3.8a8.2 8.2 0 1 0 0 16.4c1.1 0 1.9-.8 1.9-1.8 0-.7-.5-1-.5-1.6 0-.9.8-1.5 1.7-1.5h1.7a4.2 4.2 0 0 0 4.2-4.2c0-4-4-7.3-9-7.3z" />',
    '<circle cx="8" cy="9.5" r="1.05" fill="currentColor" stroke="none" />',
    '<circle cx="12" cy="7.6" r="1.05" fill="currentColor" stroke="none" />',
    '<circle cx="15.8" cy="10.2" r="1.05" fill="currentColor" stroke="none" />',
    '<circle cx="7.7" cy="13.6" r="1.05" fill="currentColor" stroke="none" />',
  ],
  user: [
    '<circle cx="12" cy="8" r="3.6" />',
    '<path d="M4.5 20c1.2-3.6 4-5.4 7.5-5.4s6.3 1.8 7.5 5.4" />',
  ],
  shirt: [
    '<path d="M9 4.5 4 7l1.8 3.4L8 9.8V20h8V9.8l2.2.6L20 7l-5-2.5c-.4 1.4-1.5 2.2-3 2.2S9.4 5.9 9 4.5z" />',
  ],
  hanger: [
    '<path d="M12 3.5a1.8 1.8 0 1 1 1.8 1.8c-.8.5-1.3 1-1.3 1.9" />',
    '<path d="M12 7.2 3.5 15a1.6 1.6 0 0 0 1.2 2.7h14.6a1.6 1.6 0 0 0 1.2-2.7L12 7.2z" />',
  ],
  wear3d: [
    '<circle cx="9.5" cy="4.8" r="1.9" />',
    '<path d="M6.8 20.5v-6L4 10.2l2.7-1.4 2.6 2h.4l2.6-2L15 10.2l-2.8 4.3v6" />',
    '<path d="M18 13.5 20.7 15v4.2L18 20.7 15.3 19.2V15L18 13.5zM15.3 15 18 16.5 20.7 15M18 16.5v4.2" />',
  ],
  walk: [
    '<circle cx="14.8" cy="4" r="1.9" />',
    '<path d="M13.2 7.2 10.8 11l2.8 1.4 1.7 4.1M10.8 11l-3.4 2.1.9 5M13.6 12.4l3.3 1.4 1 3.6M11.6 8.4l-2.9 1.5-2.9-.6M3.5 12.5h3M2.8 16.5h3" />',
  ],
  generate: [
    '<path d="M11 3.5 12.5 8 17 9.5 12.5 11 11 15.5 9.5 11 5 9.5 9.5 8 11 3.5z" />',
    '<path d="M17.8 14.5l.8 2.1 2.1.8-2.1.8-.8 2.1-.8-2.1-2.1-.8 2.1-.8.8-2.1z" />',
    '<path d="M5.5 16.5l.5 1.4 1.4.5-1.4.5-.5 1.4-.5-1.4-1.4-.5 1.4-.5.5-1.4z" />',
  ],
  copy: [
    '<rect x="9" y="9" width="11" height="11" rx="2" />',
    '<path d="M5 15V6a2 2 0 0 1 2-2h9" />',
  ],
  terminal: [
    '<rect x="3.5" y="5" width="17" height="14" rx="2.5" />',
    '<path d="M7 9.5l3 2.5-3 2.5M12.5 15H17" />',
  ],
  viewList: [
    '<path d="M8.5 6h12M8.5 12h12M8.5 18h12" />',
    '<circle cx="4.5" cy="6" r="1" fill="currentColor" stroke="none" />',
    '<circle cx="4.5" cy="12" r="1" fill="currentColor" stroke="none" />',
    '<circle cx="4.5" cy="18" r="1" fill="currentColor" stroke="none" />',
  ],
  viewGrid: [
    '<rect x="4" y="4" width="7" height="7" rx="1.8" />',
    '<rect x="13" y="4" width="7" height="7" rx="1.8" />',
    '<rect x="4" y="13" width="7" height="7" rx="1.8" />',
    '<rect x="13" y="13" width="7" height="7" rx="1.8" />',
  ],
  viewTimeline: [
    '<path d="M3.5 12h17" />',
    '<circle cx="6" cy="12" r="2.2" />',
    '<circle cx="12" cy="12" r="2.2" />',
    '<circle cx="18" cy="12" r="2.2" />',
  ],
  viewCompact: [
    '<path d="M4 7h16M4 12h9M4 17h16" />',
  ],
  trash: [
    '<path d="M4 6.5h16M9.5 6V4.8A.8.8 0 0 1 10.3 4h3.4a.8.8 0 0 1 .8.8V6M6.5 6.5l1 13h9l1-13" />',
    '<path d="M10 10v6M14 10v6" />',
  ],
  clock: [
    '<circle cx="12" cy="12" r="8.5" />',
    '<path d="M12 7.5V12l3 2" />',
  ],
  viewChips: [
    '<rect x="3" y="9" width="7.5" height="6" rx="3" />',
    '<rect x="13.5" y="9" width="7.5" height="6" rx="3" />',
  ],
  outputs: [
    '<path d="M12 4v9.5m0 0L8 9.8M12 13.5l4-3.7" />',
    '<path d="M4.5 15.5v3A1.8 1.8 0 0 0 6.3 20.3h11.4a1.8 1.8 0 0 0 1.8-1.8v-3" />',
  ],
  close: [
    '<path d="M6 6l12 12M18 6L6 18" />',
  ],
};

/** Stroke icons for the Avatar & Fit controls (sex, palettes, wear/walk,
 * generate). Same 24x24 currentColor language as NavIcon; sized by CSS. */
export function FitIcon({ name }: { name: string }) {
  const parts = FIT_PATHS[name] ?? ['<circle cx="12" cy="12" r="4" />'];
  return (
    <svg className="fit-ic-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"
      dangerouslySetInnerHTML={{ __html: parts.join('') }} />
  );
}

export function NavIcon({ name }: { name: string }) {
  const parts = PATHS[name] ?? ['<circle cx="12" cy="12" r="4" />'];
  return (
    <svg className="nav-ic-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"
      dangerouslySetInnerHTML={{ __html: parts.join('') }} />
  );
}
