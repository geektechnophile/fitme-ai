"""Digital-to-physical colour matching (Pantone TCX / Coloro).

Pure-Python deterministic engine: sRGB hex / CIE L*a*b* (D65) / spectral
reflectance in, nearest physical swatch + CIEDE2000 score out. See
``fitme.contracts.color`` for the canonical schema this package feeds.
"""

from __future__ import annotations

__all__ = [
    "LAB_DIP_THRESHOLD", "delta_e_2000", "lab_to_srgb", "make_color_spec",
    "match_color", "nearest_match", "normalize_hex", "resolve_lab",
    "srgb_to_lab", "spectral_to_lab", "swatches",
]

from fitme.color.convert import (delta_e_2000, lab_to_srgb, normalize_hex,
                                spectral_to_lab, srgb_to_lab)
from fitme.color.matcher import (LAB_DIP_THRESHOLD, make_color_spec,
                                match_color, nearest_match, resolve_lab,
                                swatches)
