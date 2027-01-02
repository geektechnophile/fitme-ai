"""Deterministic colour-space conversion (pure Python, zero GPU cost).

The digital-to-physical mapping pipeline's math core:

- sRGB ``#RRGGBB`` -> linear RGB -> CIE XYZ (sRGB/D65 matrix) -> CIELAB
  under the D65 illuminant (CIE 1931 2 degree standard observer).
- Spectral reflectance (when a lab instrument supplies it) integrated
  directly against the D65 SPD and the CIE 1931 2 degree colour-matching
  functions (10 nm tables, 400-700 nm) to XYZ, then Lab.
- CIEDE2000 (Delta E00) perceptual distance, per Sharma et al.

Everything is a pure function of its inputs: the same hex always yields
the same Lab and the same Delta E, in Python and in the TypeScript mirror
(avatar-ui/src/ui/colorMatch.ts).
"""

from __future__ import annotations

import math
import re

HEX_RE = re.compile(r"^#[0-9a-fA-F]{6}$")

# CIE D65 reference white (2 degree observer), Y normalised to 100.
D65_WHITE = (95.047, 100.0, 108.883)

# 10 nm tables, 400-700 nm: D65 relative SPD (normalised to 100 at 560 nm)
# and the CIE 1931 2 degree colour-matching functions.
_WL = tuple(range(400, 701, 10))
_D65 = (82.75, 91.49, 93.35, 86.68, 104.87, 117.01, 117.81, 114.86, 115.92,
        108.64, 109.35, 107.80, 104.79, 107.70, 104.41, 104.05, 100.00, 95.79,
        90.01, 87.70, 85.49, 83.05, 81.86, 79.81, 77.35, 74.35, 71.24, 67.97,
        64.37, 60.50, 56.68)
_XBAR = (0.0143, 0.0435, 0.1344, 0.2839, 0.3483, 0.3362, 0.2908, 0.1954, 0.0956,
         0.0320, 0.0049, 0.0093, 0.0633, 0.1655, 0.2904, 0.4334, 0.5945, 0.7621,
         0.9163, 1.0263, 1.0622, 1.0026, 0.8544, 0.6424, 0.4479, 0.2835, 0.1649,
         0.0874, 0.0468, 0.0227, 0.0114)
_YBAR = (0.0004, 0.0012, 0.0040, 0.0116, 0.0230, 0.0380, 0.0600, 0.0910, 0.1390,
         0.2080, 0.3230, 0.5030, 0.7100, 0.8620, 0.9540, 0.9950, 1.0000, 0.9520,
         0.8700, 0.7570, 0.6310, 0.5030, 0.3810, 0.2650, 0.1750, 0.1070, 0.0610,
         0.0320, 0.0170, 0.0082, 0.0041)
_ZBAR = (0.0679, 0.2074, 0.6456, 1.3856, 1.7471, 1.7721, 1.6692, 1.2876, 0.8130,
         0.4652, 0.2720, 0.1582, 0.0782, 0.0422, 0.0203, 0.0087, 0.0039, 0.0021,
         0.0010, 0.0005, 0.0002, 0.0002, 0.0001, 0.0000, 0.0000, 0.0000, 0.0000,
         0.0000, 0.0000, 0.0000)


def normalize_hex(value) -> str:
    """Validate and normalise an ``#RRGGBB`` string (lowercase)."""
    s = str(value or '').strip()
    if not HEX_RE.match(s):
        raise ValueError(f"not an #RRGGBB colour: {value!r}")
    return s.lower()


def hex_to_rgb(value: str) -> tuple[int, int, int]:
    h = normalize_hex(value)
    return int(h[1:3], 16), int(h[3:5], 16), int(h[5:7], 16)


def _srgb_channel_to_linear(c: float) -> float:
    return c / 12.92 if c <= 0.04045 else ((c + 0.055) / 1.055) ** 2.4


def _linear_to_srgb_channel(c: float) -> float:
    c = min(1.0, max(0.0, c))
    return 12.92 * c if c <= 0.0031308 else 1.055 * c ** (1.0 / 2.4) - 0.055


def srgb_to_xyz(value: str) -> tuple[float, float, float]:
    """sRGB hex -> CIE XYZ (D65, Y in 0..100) via linear RGB."""
    r, g, b = (c / 255.0 for c in hex_to_rgb(value))
    r, g, b = (_srgb_channel_to_linear(c) for c in (r, g, b))
    x = (r * 0.4123907993 + g * 0.3575843395 + b * 0.1804807884) * 100.0
    y = (r * 0.2126390059 + g * 0.7151686788 + b * 0.0721923152) * 100.0
    z = (r * 0.0193308187 + g * 0.1191947798 + b * 0.9505321522) * 100.0
    return x, y, z


def xyz_to_srgb(xyz) -> str:
    x, y, z = (float(v) / 100.0 for v in xyz)
    r = x * 3.2404542 + y * -1.5371385 + z * -0.4985314
    g = x * -0.9692660 + y * 1.8760108 + z * 0.0415560
    b = x * 0.0556434 + y * -0.2040259 + z * 1.0572252
    rgb = [round(_linear_to_srgb_channel(c) * 255) for c in (r, g, b)]
    return '#%02x%02x%02x' % tuple(min(255, max(0, v)) for v in rgb)


def xyz_to_lab(xyz, white=D65_WHITE) -> tuple[float, float, float]:
    xn, yn, zn = white

    def f(t: float) -> float:
        return t ** (1.0 / 3.0) if t > (6.0 / 29.0) ** 3 else t / (3.0 * (6.0 / 29.0) ** 2) + 4.0 / 29.0

    fx, fy, fz = f(xyz[0] / xn), f(xyz[1] / yn), f(xyz[2] / zn)
    return (116.0 * fy - 16.0, 500.0 * (fx - fy), 200.0 * (fy - fz))


def lab_to_xyz(lab) -> tuple[float, float, float]:
    xn, yn, zn = D65_WHITE
    l, a, b = (float(v) for v in lab)
    fy = (l + 16.0) / 116.0
    fx = fy + a / 500.0
    fz = fy - b / 200.0

    def finv(t: float) -> float:
        return t ** 3 if t > 6.0 / 29.0 else 3.0 * (6.0 / 29.0) ** 2 * (t - 4.0 / 29.0)

    return finv(fx) * xn, finv(fy) * yn, finv(fz) * zn


def srgb_to_lab(value: str) -> tuple[float, float, float]:
    """sRGB hex -> CIELAB (D65)."""
    return xyz_to_lab(srgb_to_xyz(value))


def lab_to_srgb(lab) -> str:
    return xyz_to_srgb(lab_to_xyz(lab))


def _interp(wavelengths, values, target):
    if target <= wavelengths[0]:
        return values[0]
    if target >= wavelengths[-1]:
        return values[-1]
    for i in range(1, len(wavelengths)):
        if target <= wavelengths[i]:
            w0, w1 = wavelengths[i - 1], wavelengths[i]
            v0, v1 = values[i - 1], values[i]
            return v0 + (v1 - v0) * (target - w0) / (w1 - w0)
    return values[-1]


def spectral_to_lab(reflectance) -> tuple[float, float, float]:
    """Spectral reflectance -> CIELAB (D65).

    Accepts reflectance sampled evenly across 400-700 nm (31 samples at
    10 nm is canonical; other counts are interpolated onto the 10 nm
    grid). Values may be fractions (0..1) or percents (0..100).
    """
    vals = [float(v) for v in reflectance]
    if len(vals) < 3:
        raise ValueError("spectral_reflectance needs at least 3 samples over 400-700 nm")
    if max(vals) > 1.5:
        vals = [v / 100.0 for v in vals]
    step = 300.0 / (len(vals) - 1)
    samples = [_interp([400.0 + i * step for i in range(len(vals))], vals, float(w))
               for w in _WL]
    denom = sum(y * s for y, s in zip(_YBAR, _D65))
    if denom <= 0:
        raise ValueError("invalid D65 weighting")
    k = 100.0 / denom
    x = sum(xb * s * r for xb, s, r in zip(_XBAR, _D65, samples)) * k
    y = sum(yb * s * r for yb, s, r in zip(_YBAR, _D65, samples)) * k
    z = sum(zb * s * r for zb, s, r in zip(_ZBAR, _D65, samples)) * k
    # White point from the same tables (perfect diffuser) so a flat
    # spectrum is exactly neutral regardless of table rounding.
    xn = sum(xb * s for xb, s in zip(_XBAR, _D65)) * k
    zn = sum(zb * s for zb, s in zip(_ZBAR, _D65)) * k
    return xyz_to_lab((x, y, z), white=(xn, 100.0, zn))


def delta_e_2000(lab1, lab2) -> float:
    """CIEDE2000 perceptual colour difference between two CIELAB colours."""
    l1, a1, b1 = (float(v) for v in lab1)
    l2, a2, b2 = (float(v) for v in lab2)
    c1 = math.hypot(a1, b1)
    c2 = math.hypot(a2, b2)
    cbar = (c1 + c2) / 2.0
    cbar7 = cbar ** 7
    g = 0.5 * (1.0 - math.sqrt(cbar7 / (cbar7 + 25.0 ** 7)))
    a1p = a1 * (1.0 + g)
    a2p = a2 * (1.0 + g)
    c1p = math.hypot(a1p, b1)
    c2p = math.hypot(a2p, b2)

    def hp(ap, b):
        if ap == 0 and b == 0:
            return 0.0
        h = math.degrees(math.atan2(b, ap))
        return h + 360.0 if h < 0 else h

    h1p, h2p = hp(a1p, b1), hp(a2p, b2)
    d_lp = l2 - l1
    d_cp = c2p - c1p
    if c1p * c2p == 0:
        d_hp = 0.0
    else:
        d_hp = h2p - h1p
        if d_hp > 180.0:
            d_hp -= 360.0
        elif d_hp < -180.0:
            d_hp += 360.0
    d_hp_big = 2.0 * math.sqrt(c1p * c2p) * math.sin(math.radians(d_hp / 2.0))
    lbarp = (l1 + l2) / 2.0
    cbarp = (c1p + c2p) / 2.0
    if c1p * c2p == 0:
        hbarp = h1p + h2p
    elif abs(h1p - h2p) <= 180.0:
        hbarp = (h1p + h2p) / 2.0
    elif h1p + h2p < 360.0:
        hbarp = (h1p + h2p + 360.0) / 2.0
    else:
        hbarp = (h1p + h2p - 360.0) / 2.0
    t = (1.0 - 0.17 * math.cos(math.radians(hbarp - 30.0))
         + 0.24 * math.cos(math.radians(2.0 * hbarp))
         + 0.32 * math.cos(math.radians(3.0 * hbarp + 6.0))
         - 0.20 * math.cos(math.radians(4.0 * hbarp - 63.0)))
    d_theta = 30.0 * math.exp(-(((hbarp - 275.0) / 25.0) ** 2))
    cbarp7 = cbarp ** 7
    rc = 2.0 * math.sqrt(cbarp7 / (cbarp7 + 25.0 ** 7))
    sl = 1.0 + (0.015 * (lbarp - 50.0) ** 2) / math.sqrt(20.0 + (lbarp - 50.0) ** 2)
    sc = 1.0 + 0.045 * cbarp
    sh = 1.0 + 0.015 * cbarp * t
    rt = -rc * math.sin(math.radians(2.0 * d_theta))
    return math.sqrt((d_lp / sl) ** 2 + (d_cp / sc) ** 2
                     + (d_hp_big / sh) ** 2 + rt * (d_cp / sc) * (d_hp_big / sh))
