import tcxSwatches from './swatches_tcx.json';
import coloroSwatches from './swatches_coloro.json';

/** Digital-to-physical colour matching (browser mirror of
 * server/fitme/color): sRGB hex -> CIELAB (D65) -> nearest Pantone TCX /
 * Coloro swatch by CIEDE2000. Pure deterministic math, zero GPU cost;
 * the same formulas and swatch tables as the Python engine, so the UI
 * badge and the exported manifest agree. A match at Delta E00 > 2.0 is
 * flagged needs_lab_dip (physical dye-house approval before factory
 * production); anything closer is auto_matched. */

export const LAB_DIP_THRESHOLD = 2.0;

export type Lab = [number, number, number];

export interface PhysicalMatch {
  system: 'TCX' | 'Coloro';
  code: string;
  name: string;
  delta_e: number;
  approval_status: 'auto_matched' | 'needs_lab_dip';
}

export interface ColorMatch {
  lab: Lab;
  tcx: PhysicalMatch;
  coloro: PhysicalMatch;
  primary: PhysicalMatch;
}

const D65_WHITE: Lab = [95.047, 100.0, 108.883];

export function srgbToLab(hex: string): Lab {
  const m = /^#?([0-9a-f]{6})$/i.exec(hex.trim());
  if (!m) throw new Error(`not an #RRGGBB colour: ${hex}`);
  const n = parseInt(m[1]!, 16);
  const lin = (c: number) => {
    const s = c / 255;
    return s <= 0.04045 ? s / 12.92 : ((s + 0.055) / 1.055) ** 2.4;
  };
  const r = lin((n >> 16) & 255);
  const g = lin((n >> 8) & 255);
  const b = lin(n & 255);
  const x = (r * 0.4123907993 + g * 0.3575843395 + b * 0.1804807884) * 100;
  const y = (r * 0.2126390059 + g * 0.7151686788 + b * 0.0721923152) * 100;
  const z = (r * 0.0193308187 + g * 0.1191947798 + b * 0.9505321522) * 100;
  const f = (t: number) => (t > (6 / 29) ** 3
    ? t ** (1 / 3)
    : t / (3 * (6 / 29) ** 2) + 4 / 29);
  const fx = f(x / D65_WHITE[0]);
  const fy = f(y / D65_WHITE[1]);
  const fz = f(z / D65_WHITE[2]);
  return [116 * fy - 16, 500 * (fx - fy), 200 * (fy - fz)];
}

/** CIEDE2000 perceptual colour difference between two CIELAB colours. */
export function deltaE2000(lab1: Lab, lab2: Lab): number {
  const [l1, a1, b1] = lab1;
  const [l2, a2, b2] = lab2;
  const c1 = Math.hypot(a1, b1);
  const c2 = Math.hypot(a2, b2);
  const cbar = (c1 + c2) / 2;
  const cbar7 = cbar ** 7;
  const g = 0.5 * (1 - Math.sqrt(cbar7 / (cbar7 + 25 ** 7)));
  const a1p = a1 * (1 + g);
  const a2p = a2 * (1 + g);
  const c1p = Math.hypot(a1p, b1);
  const c2p = Math.hypot(a2p, b2);
  const hp = (ap: number, b: number) => {
    if (ap === 0 && b === 0) return 0;
    const h = (Math.atan2(b, ap) * 180) / Math.PI;
    return h < 0 ? h + 360 : h;
  };
  const h1p = hp(a1p, b1);
  const h2p = hp(a2p, b2);
  const dLp = l2 - l1;
  const dCp = c2p - c1p;
  let dHp = 0;
  if (c1p * c2p !== 0) {
    dHp = h2p - h1p;
    if (dHp > 180) dHp -= 360;
    else if (dHp < -180) dHp += 360;
  }
  const dHpBig = 2 * Math.sqrt(c1p * c2p) * Math.sin((dHp * Math.PI) / 360);
  const lbarp = (l1 + l2) / 2;
  const cbarp = (c1p + c2p) / 2;
  let hbarp: number;
  if (c1p * c2p === 0) hbarp = h1p + h2p;
  else if (Math.abs(h1p - h2p) <= 180) hbarp = (h1p + h2p) / 2;
  else if (h1p + h2p < 360) hbarp = (h1p + h2p + 360) / 2;
  else hbarp = (h1p + h2p - 360) / 2;
  const rad = Math.PI / 180;
  const t = 1 - 0.17 * Math.cos((hbarp - 30) * rad)
    + 0.24 * Math.cos(2 * hbarp * rad)
    + 0.32 * Math.cos((3 * hbarp + 6) * rad)
    - 0.2 * Math.cos((4 * hbarp - 63) * rad);
  const dTheta = 30 * Math.exp(-(((hbarp - 275) / 25) ** 2));
  const cbarp7 = cbarp ** 7;
  const rc = 2 * Math.sqrt(cbarp7 / (cbarp7 + 25 ** 7));
  const sl = 1 + (0.015 * (lbarp - 50) ** 2) / Math.sqrt(20 + (lbarp - 50) ** 2);
  const sc = 1 + 0.045 * cbarp;
  const sh = 1 + 0.015 * cbarp * t;
  const rt = -rc * Math.sin(2 * dTheta * rad);
  return Math.sqrt(
    (dLp / sl) ** 2 + (dCp / sc) ** 2 + (dHpBig / sh) ** 2
    + rt * (dCp / sc) * (dHpBig / sh));
}

interface SwatchRow { code: string; name: string; hex: string }
interface SwatchLab extends SwatchRow { system: 'TCX' | 'Coloro'; lab: Lab }

const TABLES: Record<'TCX' | 'Coloro', SwatchLab[]> = {
  TCX: (tcxSwatches as SwatchRow[]).map(r => ({ ...r, system: 'TCX' as const, lab: srgbToLab(r.hex) })),
  Coloro: (coloroSwatches as SwatchRow[]).map(r => ({ ...r, system: 'Coloro' as const, lab: srgbToLab(r.hex) })),
};

function nearestMatch(lab: Lab, system: 'TCX' | 'Coloro'): PhysicalMatch {
  let best: SwatchLab | null = null;
  let bestD = Infinity;
  for (const sw of TABLES[system]) {
    const d = deltaE2000(lab, sw.lab);
    if (d < bestD) { bestD = d; best = sw; }
  }
  const delta_e = Math.round(bestD * 10000) / 10000;
  return {
    system,
    code: best!.code,
    name: best!.name,
    delta_e,
    approval_status: delta_e > LAB_DIP_THRESHOLD ? 'needs_lab_dip' : 'auto_matched',
  };
}

/** Resolve a screen hex to its nearest physical TCX and Coloro swatches
 * (the closer one is primary). */
export function matchPhysicalColor(hex: string): ColorMatch {
  const lab = srgbToLab(hex);
  const tcx = nearestMatch(lab, 'TCX');
  const coloro = nearestMatch(lab, 'Coloro');
  return { lab, tcx, coloro, primary: tcx.delta_e <= coloro.delta_e ? tcx : coloro };
}
