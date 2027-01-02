import { describe, expect, it } from 'vitest';
import { resolveTheme, THEME_STORAGE_KEY } from '../src/ui/theme';

describe('app theme (day/night)', () => {
  it('defaults to night (dark) with nothing stored', () => {
    expect(resolveTheme(null)).toBe('dark');
    expect(resolveTheme(undefined)).toBe('dark');
    expect(resolveTheme('')).toBe('dark');
  });

  it('honours a stored day/night choice', () => {
    expect(resolveTheme('light')).toBe('light');
    expect(resolveTheme('dark')).toBe('dark');
  });

  it('ignores unknown stored values', () => {
    expect(resolveTheme('sepia')).toBe('dark');
    expect(resolveTheme('LIGHT')).toBe('dark');
  });

  it('persists under the fitme.theme key', () => {
    expect(THEME_STORAGE_KEY).toBe('fitme.theme');
  });
});
