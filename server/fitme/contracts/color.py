"""Canonical garment/material colour schema (fitme.contracts).

Every colour that crosses a component boundary — UI pick, job payload,
garment manifest, tailor/factory tech pack — is described by one record:

- ``srgb_hex``: ``#RRGGBB`` (24-bit), what the 3D stage renders.
- ``cie_lab``: ``[L*, a*, b*]`` under D65 (derived deterministically).
- ``spectral_reflectance``: optional instrument curve over 400-700 nm.
- ``physical_match``: the nearest factory swatch
  ``{system: TCX | Coloro, code, name, delta_e, approval_status}`` where
  ``approval_status`` is ``auto_matched`` (Delta E00 <= 2.0) or
  ``needs_lab_dip`` (physical dye-house approval required first).

``normalize_color_spec`` validates any partial input colour description
and returns the canonical record with the physical match resolved by
``fitme.color`` — production never relies on the raw screen hex alone.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from fitme.color.convert import HEX_RE


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class PhysicalMatch(_Strict):
    system: Literal["TCX", "Coloro"]
    code: str
    name: str
    delta_e: float = Field(ge=0.0)
    approval_status: Literal["auto_matched", "needs_lab_dip"]


class ColorSpec(_Strict):
    srgb_hex: str
    cie_lab: tuple[float, float, float] | None = None
    spectral_reflectance: list[float] | None = None
    illuminant: str = "D65"
    physical_match: PhysicalMatch | None = None
    matches: dict[str, PhysicalMatch] | None = None

    @field_validator("srgb_hex")
    @classmethod
    def _hex_ok(cls, v: str) -> str:
        if not HEX_RE.match(str(v or "")):
            raise ValueError(f"srgb_hex must be #RRGGBB, got {v!r}")
        return str(v).lower()

    @field_validator("cie_lab")
    @classmethod
    def _lab_len(cls, v):
        if v is not None and len(v) != 3:
            raise ValueError("cie_lab must be [L*, a*, b*]")
        return v


def normalize_color_spec(spec: dict | None) -> dict:
    """Validate a partial colour description and return the canonical
    record (srgb_hex + cie_lab + resolved physical_match). Raises
    ValueError on anything unusable."""
    from fitme.color.matcher import make_color_spec

    if not spec or not isinstance(spec, dict):
        raise ValueError("a colour spec is required (srgb_hex, cie_lab, or spectral_reflectance)")
    canonical = make_color_spec(spec)
    # Round-trip through the schema so consumers can trust the shape.
    ColorSpec.model_validate(canonical)
    return canonical


def match_color(spec: dict) -> dict:
    """Resolve a colour description to its physical TCX/Coloro match."""
    return normalize_color_spec(spec)
