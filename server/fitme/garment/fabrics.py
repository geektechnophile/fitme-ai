"""Physical and visual presets for the eight catalogue fabrics.

Physics numbers are in Blender's cloth units and were tuned on the test bodies, not measured on
real cloth. Change them here and every template follows.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass

from fitme.garment.spec import Fabric


@dataclass(frozen=True)
class FabricPreset:
    mass: float
    tension: float
    compression: float
    shear: float
    bending: float
    damping: float
    friction: float
    thickness: float  # metres, rendered
    roughness: float
    sheen: float
    weave: str  # which surface texture to draw
    weave_scale: float  # threads per metre as drawn, coarser than life so it reads on video
    bump: float

    def to_dict(self) -> dict:
        return asdict(self)


PRESETS: dict[Fabric, FabricPreset] = {
    Fabric.cotton: FabricPreset(0.30, 15, 15, 15, 0.5, 5, 10, 0.0012, 0.85, 0.15, "plain", 700, 0.25),
    Fabric.denim: FabricPreset(0.80, 40, 35, 35, 6.0, 20, 14, 0.0020, 0.80, 0.05, "twill", 420, 0.55),
    Fabric.wool: FabricPreset(0.50, 25, 25, 20, 2.5, 8, 14, 0.0022, 0.92, 0.35, "twill", 520, 0.40),
    Fabric.silk: FabricPreset(0.18, 8, 8, 6, 0.08, 1.5, 6, 0.0008, 0.38, 0.30, "satin", 900, 0.10),
    Fabric.linen: FabricPreset(0.30, 20, 20, 15, 1.0, 5, 11, 0.0013, 0.90, 0.10, "plain", 480, 0.45),
    Fabric.jersey: FabricPreset(0.25, 8, 8, 6, 0.2, 5, 12, 0.0014, 0.88, 0.20, "knit", 520, 0.30),
    Fabric.fleece: FabricPreset(0.40, 12, 12, 10, 1.5, 8, 15, 0.0035, 0.97, 0.60, "fleece", 260, 0.70),
    Fabric.polyester: FabricPreset(0.22, 15, 15, 12, 0.5, 4, 8, 0.0010, 0.55, 0.15, "plain", 800, 0.15),
    Fabric.leather: FabricPreset(0.70, 45, 45, 40, 5.0, 20, 12, 0.0018, 0.42, 0.05, "grain", 300, 0.35),
}
