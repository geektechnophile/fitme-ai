/** Inline stroke icons for the shell nav (single set, currentColor).
 * Kept dependency-free: 24x24 grid, round caps, sized by CSS (.nav-ic svg). */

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

export function NavIcon({ name }: { name: string }) {
  const parts = PATHS[name] ?? ['<circle cx="12" cy="12" r="4" />'];
  return (
    <svg className="nav-ic-svg" viewBox="0 0 24 24" fill="none" stroke="currentColor"
      strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true"
      dangerouslySetInnerHTML={{ __html: parts.join('') }} />
  );
}
