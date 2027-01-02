"""Digital-to-physical colour matching against Pantone TCX / Coloro.

A screen colour (sRGB hex, optionally with CIE L*a*b* or a spectral
reflectance curve) is resolved to the nearest physical swatch in each
system by CIEDE2000 distance. A match at Delta E00 > 2.0 is flagged
``needs_lab_dip`` (the dye house must approve a physical lab dip before
factory production); anything closer is ``auto_matched``.

The swatch tables are a local static reference subset carrying the
published screen-equivalent hex of each code (Lab is derived from that
hex deterministically, so Python and the TypeScript mirror agree).
Licensed full Pantone TCX / Coloro libraries should replace the JSON
tables in production without changing this matcher.
"""

from __future__ import annotations

import json
from functools import cache
from pathlib import Path

from fitme.color.convert import (delta_e_2000, lab_to_srgb, normalize_hex,
                                spectral_to_lab, srgb_to_lab)

LAB_DIP_THRESHOLD = 2.0
_HERE = Path(__file__).parent


@cache
def _load(system: str) -> tuple[dict, ...]:
    rows = json.loads((_HERE / f"swatches_{system.lower()}.json").read_text())
    swatches = []
    for row in rows:
        swatches.append({
            "system": system,
            "code": str(row["code"]),
            "name": str(row["name"]),
            "hex": normalize_hex(row["hex"]),
            "lab": srgb_to_lab(str(row["hex"])),
        })
    return tuple(swatches)


def swatches(system: str) -> tuple[dict, ...]:
    if system not in ("TCX", "Coloro"):
        raise ValueError(f"unknown swatch system {system!r} (TCX | Coloro)")
    return _load(system)


def _approval(delta_e: float) -> str:
    return "needs_lab_dip" if delta_e > LAB_DIP_THRESHOLD else "auto_matched"


def _round_lab(lab) -> list[float]:
    return [round(float(v), 4) for v in lab]


def nearest_match(lab, system: str) -> dict:
    """The physical_match record for the nearest swatch in one system."""
    best = None
    for sw in swatches(system):
        d = delta_e_2000(lab, sw["lab"])
        if best is None or d < best[0]:
            best = (d, sw)
    d, sw = best
    d = round(float(d), 4)
    return {
        "system": system,
        "code": sw["code"],
        "name": sw["name"],
        "delta_e": d,
        "approval_status": _approval(d),
    }


def resolve_lab(spec: dict) -> tuple[float, float, float]:
    """CIELAB (D65) from any supported colour description.

    Precedence: spectral reflectance (instrument truth) -> CIE L*a*b*
    -> sRGB hex. Raises ValueError when nothing usable is present.
    """
    if spec.get("spectral_reflectance"):
        return spectral_to_lab(spec["spectral_reflectance"])
    lab = spec.get("cie_lab") or spec.get("lab")
    if lab:
        vals = tuple(float(v) for v in lab)
        if len(vals) != 3:
            raise ValueError("cie_lab must be [L*, a*, b*]")
        return vals
    hex_value = spec.get("srgb_hex") or spec.get("hex") or spec.get("colour")
    if hex_value:
        return srgb_to_lab(hex_value)
    raise ValueError("a colour needs srgb_hex, cie_lab, or spectral_reflectance")


def make_color_spec(spec: dict | None) -> dict:
    """Canonical colour record for contracts, manifests and tech packs.

    Input may carry any of srgb_hex / cie_lab / spectral_reflectance.
    Output always carries srgb_hex + cie_lab (D65) plus the nearest
    physical match in each system: ``physical_match`` is the closer of
    the two, ``matches`` keeps both systems' records.
    """
    spec = dict(spec or {})
    lab = resolve_lab(spec)
    tcx = nearest_match(lab, "TCX")
    coloro = nearest_match(lab, "Coloro")
    primary = tcx if tcx["delta_e"] <= coloro["delta_e"] else coloro
    out = {
        "srgb_hex": normalize_hex(spec.get("srgb_hex") or spec.get("hex")
                                  or spec.get("colour") or lab_to_srgb(lab)),
        "cie_lab": _round_lab(lab),
        "illuminant": "D65",
        "physical_match": primary,
        "matches": {"TCX": tcx, "Coloro": coloro},
    }
    if spec.get("spectral_reflectance"):
        out["spectral_reflectance"] = [float(v) for v in spec["spectral_reflectance"]]
    return out


def match_color(spec: dict) -> dict:
    """Public matcher entry point: canonical spec + physical matches."""
    return make_color_spec(spec)
