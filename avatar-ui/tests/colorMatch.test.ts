import { describe, expect, it } from 'vitest';
import {
  LAB_DIP_THRESHOLD, deltaE2000, matchPhysicalColor, srgbToLab,
} from '../src/ui/colorMatch';

describe('srgbToLab (known sRGB -> CIELAB D65 conversions)', () => {
  const cases: Record<string, [number, number, number]> = {
    '#ffffff': [100, 0, 0],
    '#000000': [0, 0, 0],
    '#ff0000': [53.24, 80.09, 67.20],
    '#00ff00': [87.73, -86.18, 83.18],
    '#0000ff': [32.30, 79.19, -107.86],
    '#808080': [53.59, 0, 0],
  };
  for (const [hex, expected] of Object.entries(cases)) {
    it(`${hex} -> Lab ${expected.join(', ')}`, () => {
      const lab = srgbToLab(hex);
      expect(lab[0]).toBeCloseTo(expected[0]!, 1);
      expect(lab[1]).toBeCloseTo(expected[1]!, 1);
      expect(lab[2]).toBeCloseTo(expected[2]!, 1);
    });
  }
  it('rejects non-hex colours', () => {
    expect(() => srgbToLab('red')).toThrow();
    expect(() => srgbToLab('#12345')).toThrow();
  });
});

describe('deltaE2000 (CIEDE2000)', () => {
  it('self-match is exactly 0.0', () => {
    const lab = srgbToLab('#0f4c81');
    expect(deltaE2000(lab, lab)).toBe(0);
    expect(deltaE2000([50, 2.6772, -79.7751], [50, 2.6772, -79.7751])).toBe(0);
  });
  it('matches the Sharma reference pair (2.0425)', () => {
    expect(deltaE2000([50, 2.6772, -79.7751], [50, 0, -82.7485])).toBeCloseTo(2.0425, 3);
  });
});

describe('matchPhysicalColor (TCX / Coloro + lab-dip gate)', () => {
  it('exact swatch hex self-matches at ΔE00 0.0, auto_matched', () => {
    const m = matchPhysicalColor('#0f4c81'); // 19-4052 TCX Classic Blue
    expect(m.tcx.code).toBe('19-4052 TCX');
    expect(m.tcx.delta_e).toBe(0);
    expect(m.primary.approval_status).toBe('auto_matched');
    expect(m.coloro.system).toBe('Coloro');
  });
  it('flags ΔE00 > 2.0 as needs_lab_dip', () => {
    expect(LAB_DIP_THRESHOLD).toBe(2.0);
    const m = matchPhysicalColor('#123456');
    expect(m.primary.delta_e).toBeGreaterThan(LAB_DIP_THRESHOLD);
    expect(m.primary.approval_status).toBe('needs_lab_dip');
    expect(m.coloro.approval_status).toBe('needs_lab_dip');
  });
  it('near miss stays auto_matched', () => {
    const m = matchPhysicalColor('#0e4b80');
    expect(m.primary.delta_e).toBeLessThanOrEqual(LAB_DIP_THRESHOLD);
    expect(m.primary.approval_status).toBe('auto_matched');
  });
});
