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
    # Extended fan-deck presets (tuned by analogy to the nearest base cloth;
    # planning values, like the rest of this chart).
    Fabric.satin: FabricPreset(0.22, 10, 10, 10, 0.12, 2, 7, 0.0020, 0.38, 0.18, "satin", 700, 0.18),
    Fabric.velvet: FabricPreset(0.45, 22, 22, 20, 1.8, 7, 16, 0.0030, 0.97, 0.80, "fleece", 300, 0.50),
    Fabric.chiffon: FabricPreset(0.08, 5, 5, 5, 0.03, 1.5, 4, 0.0005, 0.60, 0.40, "plain", 950, 0.08),
    Fabric.crepe: FabricPreset(0.30, 16, 16, 14, 0.7, 5, 10, 0.0015, 0.95, 0.35, "plain", 650, 0.35),
    Fabric.tweed: FabricPreset(0.55, 28, 26, 24, 3.0, 8, 16, 0.0025, 0.94, 0.30, "twill", 380, 0.50),
    Fabric.corduroy: FabricPreset(0.40, 24, 22, 20, 1.6, 6, 14, 0.0022, 0.92, 0.25, "twill", 300, 0.45),
    Fabric.canvas: FabricPreset(0.50, 32, 30, 28, 2.2, 7, 13, 0.0020, 0.90, 0.10, "plain", 420, 0.50),
    Fabric.organza: FabricPreset(0.10, 12, 12, 10, 0.5, 3, 5, 0.0006, 0.45, 0.50, "plain", 900, 0.12),
}


# ---------------------------------------------------------------- walk cloth dynamics
# The owner's 24 Dec spec defines the cloth kinematics of each walk category. Those
# are SIMULATION dynamics (inertia, fold depth, settling), layered on top of the
# fabric's own character — silk still flows like silk on an adult male's heavy walk.

# scale keys a profile may use, and the fabric number each one multiplies
PROFILE_KEYS = ("mass", "tension", "bend", "damping", "air")


def effective(preset: FabricPreset, profile: dict | None) -> dict:
    """The fabric's numbers after the walk category's dynamics profile is applied.

    Returns mass, tension (tension/compression/shear), bending, damping and air
    (air damping multiplier — the sim's own base air value is scaled by it)."""
    p = profile or {}

    def scale(key: str) -> float:
        try:
            return max(float(p.get(key, 1.0)), 0.05)
        except (TypeError, ValueError):
            return 1.0

    return {
        "mass": preset.mass * scale("mass"),
        "tension": preset.tension * scale("tension"),
        "compression": preset.compression * scale("tension"),
        "shear": preset.shear * scale("tension"),
        "bending": preset.bending * scale("bend"),
        "damping": preset.damping * scale("damping"),
        "air": scale("air"),
    }
