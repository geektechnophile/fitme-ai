"""The garment spec contract.

The requirement's eight selector fields (``garment_type``, ``ease_cm``, ``fabric_gsm``,
``stretch_pct``, ``neckline``, ``sleeve``, ``length``, ``seam_allowance_cm``) are kept
verbatim, because a VLM can reliably fill them. They are *not* enough to draft a
pattern, so a typed ``design`` block carries the block-level parameters the drafting
engine needs. A VLM never invents geometry; it only fills validated fields.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator, model_validator

Silhouette = Literal["top", "dress", "skirt", "trousers"]


class Design(BaseModel):
    """Block parameters. Defaults are the safe, retail-standard choice."""

    silhouette: Silhouette = "top"
    neckline: Literal["crew", "v", "scoop", "square", "collar", "band"] = "crew"
    sleeve: Literal["none", "cap", "short", "elbow", "long"] = "short"
    length: Literal["crop", "hip", "tunic", "knee", "midi", "maxi", "ankle"] = "hip"
    darts: bool = False
    flare_mm: float = Field(0.0, ge=-40.0, le=400.0)
    hem_sag_mm: float = Field(0.0, ge=0.0, le=80.0)
    cap_ease_mm: float = Field(6.0, ge=0.0, le=25.0)
    armhole_fullness_front: float = Field(1.0, ge=0.6, le=1.6)
    armhole_fullness_back: float = Field(1.06, ge=0.6, le=1.6)
    trouser_hem_mm: float = Field(190.0, ge=120.0, le=320.0)
    waistband_mm: float = Field(40.0, ge=25.0, le=80.0)

    # silhouette/selector coherence is checked on GarmentSpec, after the eight
    # selector fields have been synced into this block


class GarmentSpec(BaseModel):
    schema_version: str = "1.0"
    id: str
    name: str
    gender: Literal["male", "female"]
    category: str = "top"
    garment_type: str = "shirt"

    avatar: str
    ease_cm: float = Field(6.0, ge=-6.0, le=40.0)
    fabric_gsm: int = Field(180, ge=40, le=800)
    stretch_pct: float = Field(0.0, ge=0.0, le=60.0)
    neckline: Literal["crew", "v", "scoop", "square", "collar", "band"] = "crew"
    sleeve: Literal["none", "cap", "short", "elbow", "long"] = "short"
    length: Literal["crop", "hip", "tunic", "knee", "midi", "maxi", "ankle"] = "hip"
    seam_allowance_cm: float = Field(1.0, ge=0.3, le=2.5)

    design: Design = Design()

    @field_validator("avatar")
    @classmethod
    def _avatar_shape(cls, v: str) -> str:
        allowed = {"male-s", "male-m", "male-l", "female-s", "female-m", "female-l"}
        if v not in allowed:
            raise ValueError(f"avatar must be one of {sorted(allowed)}")
        return v

    @model_validator(mode="after")
    def _sync_design(self) -> GarmentSpec:
        """The eight selector fields win; the design block is filled to match."""
        self.design = self.design.model_copy(
            update={
                "neckline": self.neckline,
                "sleeve": self.sleeve,
                "length": self.length,
            }
        )
        gender = "male" if self.avatar.startswith("male") else "female"
        if self.gender != gender:
            raise ValueError(f"avatar {self.avatar!r} does not match gender {self.gender!r}")
        sil = self.design.silhouette
        if sil in {"skirt", "trousers"} and self.sleeve != "none":
            raise ValueError(f"a {sil} garment cannot have a sleeve")
        if sil == "dress" and self.design.darts:
            raise ValueError("dresses use side-seam suppression, not waist darts (darts=False)")
        return self

    def compatibility_warnings(self) -> list[str]:
        """Soft checks - a VLM can emit a legal-but-nonsensical spec."""
        out: list[str] = []
        if self.stretch_pct > 20 and self.fabric_gsm > 300:
            out.append("high stretch on a heavy fabric (>300 gsm) is unusual")
        if self.stretch_pct == 0 and self.ease_cm < 2 and self.garment_type != "corset":
            out.append("woven fabric with <2 cm ease will not wear")
        if self.fabric_gsm > 400 and self.design.sleeve in {"cap"}:
            out.append("heavy fabric with a cap sleeve is a poor pairing")
        return out

    @property
    def sa_mm(self) -> float:
        return self.seam_allowance_cm * 10.0


__all__ = ["GarmentSpec", "Design", "Silhouette"]
