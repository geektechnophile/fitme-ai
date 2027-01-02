/** Day/night theme: persisted in localStorage, applied as
 * `data-theme` on <html> (index.html sets it pre-paint to avoid a
 * flash). CSS consumes it via :root variables plus a light-scheme
 * override block in styles.css. Default is night (dark), matching
 * the app's original retro-dark look. */

export type AppTheme = 'dark' | 'light';

export const THEME_STORAGE_KEY = 'fitme.theme';

export function resolveTheme(stored: string | null | undefined): AppTheme {
  return stored === 'light' ? 'light' : 'dark';
}

export function themeFromStorage(): AppTheme {
  try {
    return resolveTheme(globalThis.localStorage?.getItem(THEME_STORAGE_KEY));
  } catch {
    return 'dark';
  }
}

export function storeTheme(theme: AppTheme): void {
  try {
    globalThis.localStorage?.setItem(THEME_STORAGE_KEY, theme);
  } catch { /* private mode */ }
}

/** Apply a theme to the document and persist it. */
export function applyTheme(theme: AppTheme): void {
  document.documentElement.dataset.theme = theme;
  storeTheme(theme);
  document.querySelector('meta[name="theme-color"]')
    ?.setAttribute('content', theme === 'light' ? '#edf0f5' : '#141a26');
}
