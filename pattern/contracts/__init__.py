"""The interfaces between the three components. Pure data, no geometry, no HTTP.

    selector  --spec.json-->  drafter  --panels.json + stitch_pairs.json-->  cad

Everything that crosses a component boundary is defined here, once, so a stage can be
run on its own (and trusted on its own) without importing the stage that feeds it.
"""

from __future__ import annotations

from .artifacts import (
    ARTIFACT_VERSION,
    CutCheck,
    PanelsArtifact,
    SpecArtifact,
    StitchPairsArtifact,
    read_json,
    write_json,
)
from .spec import Design, GarmentSpec, Silhouette

__all__ = [
    "ARTIFACT_VERSION",
    "CutCheck",
    "Design",
    "GarmentSpec",
    "PanelsArtifact",
    "Silhouette",
    "SpecArtifact",
    "StitchPairsArtifact",
    "read_json",
    "write_json",
]
