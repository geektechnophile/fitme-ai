"""Fabric spec -> cloth-physics parameters (``sim/fabric.json``).

Written by Stage 3 (no Blender needed), read by Stage 4. Keeping the mapping in
one pure function means the same fabric behaves identically whether the solver
is Blender Cloth, PyGarment + Warp, or anything added later.

The numbers are engineering approximations calibrated to feel right at sim
scale, not measured material constants: gsm drives mass and bending, stretch
drives in-plane compliance, and the family sets the baseline drape.
"""

from __future__ import annotations

import json
from pathlib import Path

from pipeline.schema import GarmentSpec, MaterialType

__all__ = ["fabric_profile", "write_fabric"]

#: Baseline per material family: (bending, structural, shear, damping, friction)
_BASELINES = {
    MaterialType.cotton: (0.62, 24.0, 8.0, 6.0, 0.45),
    MaterialType.denim: (1.55, 62.0, 20.0, 8.0, 0.62),
    MaterialType.silk: (0.16, 9.0, 3.0, 3.5, 0.22),
    MaterialType.sheer: (0.09, 6.0, 2.2, 2.5, 0.18),
    MaterialType.knit: (0.28, 7.5, 2.5, 4.0, 0.38),
}


def fabric_profile(spec: GarmentSpec) -> dict:
    """Return the normalised physics profile consumed by the Blender stage."""
    bending, structural, shear, damping, friction = _BASELINES[spec.material_type]

    # Heavier cloth = more mass per area and stiffer in bending (approx sqrt law).
    mass_kg_m2 = spec.fabric_gsm / 1000.0
    weight_factor = (spec.fabric_gsm / 160.0) ** 0.5
    bending *= weight_factor
    damping *= max(0.6, min(1.8, weight_factor))

    # Stretch softens the in-plane response (knit/jersey stretch a lot).
    stretch = max(0.0, min(100.0, spec.stretch_pct)) / 100.0
    structural *= max(0.08, 1.0 - 0.85 * stretch)
    shear *= max(0.15, 1.0 - 0.7 * stretch)
    bending *= max(0.3, 1.0 - 0.45 * stretch)

    thickness_mm = max(0.25, min(3.0, 0.18 + spec.fabric_gsm / 420.0))
    return {
        "schema": "fitme.fabric/1",
        "material": spec.material_type.value,
        "gsm": spec.fabric_gsm,
        "stretch_pct": spec.stretch_pct,
        "mass_kg_m2": round(mass_kg_m2, 4),
        "structural_stiffness": round(structural, 3),
        "bending_stiffness": round(bending, 4),
        "shear_stiffness": round(shear, 3),
        "tension_damping": round(damping, 3),
        "compression_stiffness": round(structural * 0.85, 3),
        "friction": round(friction, 3),
        "thickness_mm": round(thickness_mm, 3),
        "sim_resolution_note": "bake coarse (this profile), subdivide after bake",
        "shading": _shading(spec),
    }


def _shading(spec: GarmentSpec) -> dict:
    """Principled BSDF hints for Stage 5 (sheen/fuzz are what sell cloth)."""
    base = {
        MaterialType.cotton: {"sheen": 0.25, "sheen_roughness": 0.35, "roughness": 0.72, "fuzz": 0.15},
        MaterialType.denim: {"sheen": 0.12, "sheen_roughness": 0.45, "roughness": 0.82, "fuzz": 0.10},
        MaterialType.silk: {"sheen": 0.55, "sheen_roughness": 0.18, "roughness": 0.32, "fuzz": 0.05},
        MaterialType.sheer: {"sheen": 0.35, "sheen_roughness": 0.2, "roughness": 0.4, "fuzz": 0.05, "alpha": 0.55},
        MaterialType.knit: {"sheen": 0.3, "sheen_roughness": 0.3, "roughness": 0.78, "fuzz": 0.22},
    }[spec.material_type]
    base["base_color_hint"] = {
        MaterialType.cotton: [0.82, 0.82, 0.78],
        MaterialType.denim: [0.14, 0.22, 0.38],
        MaterialType.silk: [0.78, 0.72, 0.58],
        MaterialType.sheer: [0.9, 0.9, 0.92],
        MaterialType.knit: [0.55, 0.52, 0.5],
    }[spec.material_type]
    return base


def write_fabric(spec: GarmentSpec, path: str | Path) -> Path:
    target = Path(path)
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(json.dumps(fabric_profile(spec), indent=2) + "\n", encoding="utf-8")
    return target
