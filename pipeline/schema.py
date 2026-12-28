"""Typed data contract shared by every stage of the pipeline.

Two artifacts are validated here because they cross the process boundary most
often and are the most expensive to debug when malformed:

* ``spec.json``        -- Stage 1 output, consumed by Stages 2, 4 and 5.
* ``stitch_pairs.json`` -- Stage 2 output, consumed by Stage 3 (QA + DXF) and
  Stage 4 (sewing springs).

Both are strict: unknown keys are rejected, so a model that hallucinates an
extra field fails at the boundary instead of silently poisoning downstream
stages.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections.abc import Mapping
from enum import Enum
from pathlib import Path
from typing import Any

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

__all__ = [
    "EaseSpec",
    "GarmentSpec",
    "MaterialType",
    "Measurements",
    "SIZE_TABLE",
    "StitchGraph",
    "StitchPair",
    "StitchType",
    "EDGE_REF_PATTERN",
]


class MaterialType(str, Enum):
    """Fabric family. Drives physics (Stage 4) and shading (Stage 5)."""

    cotton = "cotton"
    denim = "denim"
    silk = "silk"
    sheer = "sheer"
    knit = "knit"


class StitchType(str, Enum):
    lockstitch = "lockstitch"
    overlock = "overlock"
    topstitch = "topstitch"


#: Recognised garment families. Anything else is kept as a slug (the procedural
#: block generator falls back to a bodice), so the schema never blocks a request.
KNOWN_CATEGORIES = (
    "shirt",
    "tee",
    "blouse",
    "top",
    "dress",
    "trousers",
    "skirt",
    "jacket",
    "coat",
    "hoodie",
    "shorts",
    "jumpsuit",
    "vest",
)

CATEGORY_SYNONYMS = {
    "t-shirt": "tee",
    "tshirt": "tee",
    "t shirt": "tee",
    "teeshirt": "tee",
    "shirts": "shirt",
    "button-down": "shirt",
    "button down": "shirt",
    "chemise": "blouse",
    "gown": "dress",
    "frock": "dress",
    "pants": "trousers",
    "trouser": "trousers",
    "chinos": "trousers",
    "jeans": "trousers",
    "slacks": "trousers",
    "shorts": "shorts",
    "sweatshirt": "hoodie",
    "sweater": "hoodie",
    "pullover": "hoodie",
    "skirt": "skirt",
    "blazer": "jacket",
    "parka": "coat",
}

#: Default body measurements (cm) used when the request omits them. Values are
#: standard EU grading-scheme body measurements, not garment measurements.
SIZE_TABLE: dict[str, dict[str, float]] = {
    "XS": {"chest": 82.0, "waist": 66.0, "hip": 90.0, "height": 166.0, "shoulder": 39.0},
    "S": {"chest": 88.0, "waist": 72.0, "hip": 96.0, "height": 170.0, "shoulder": 40.5},
    "M": {"chest": 94.0, "waist": 78.0, "hip": 102.0, "height": 174.0, "shoulder": 42.0},
    "L": {"chest": 100.0, "waist": 85.0, "hip": 109.0, "height": 177.0, "shoulder": 43.5},
    "XL": {"chest": 107.0, "waist": 92.0, "hip": 116.0, "height": 180.0, "shoulder": 45.0},
    "XXL": {"chest": 114.0, "waist": 100.0, "hip": 124.0, "height": 182.0, "shoulder": 46.5},
}

#: ``panel_id:edge_id``. Panel ids come from ``panels_raw.svg`` group ids.
EDGE_REF_PATTERN = re.compile(r"^(?P<panel>[A-Za-z0-9_.\-]+)\s*:\s*(?P<edge>[A-Za-z0-9_.\-]+)$")


def _slug(value: Any) -> str:
    text = str(value).strip().lower()
    text = CATEGORY_SYNONYMS.get(text, text)
    text = re.sub(r"[^a-z0-9]+", "_", text).strip("_")
    return text or "garment"


class Measurements(BaseModel):
    """Body measurements in centimetres.

    ``shoulder`` is the *total* shoulder width across the back, not the
    half-shoulder used while drafting.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    chest: float = Field(gt=30, lt=220, description="Full bust/chest circumference, cm")
    waist: float = Field(gt=30, lt=220, description="Natural waist circumference, cm")
    hip: float = Field(gt=30, lt=220, description="Full hip circumference, cm")
    height: float = Field(gt=110, lt=240, description="Body height, cm")
    shoulder: float = Field(gt=20, lt=70, description="Total shoulder width, cm")

    @classmethod
    def from_size(cls, size: str) -> Measurements:
        key = str(size).strip().upper().replace("US_", "").replace("EU_", "")
        table = SIZE_TABLE.get(key)
        if table is None:
            table = SIZE_TABLE["M"]
        return cls(**table)


class EaseSpec(BaseModel):
    """Wearing ease added to body measurements, cm. Negative for knits."""

    model_config = ConfigDict(extra="forbid")

    chest: float = Field(default=6.0, ge=-20, le=60)
    waist: float = Field(default=4.0, ge=-20, le=60)
    hip: float = Field(default=5.0, ge=-20, le=60)

    @model_validator(mode="before")
    @classmethod
    def _from_scalar(cls, value: Any) -> Any:
        """Accept ``"ease_cm": 4`` and spread it across all three zones."""
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return {"chest": float(value), "waist": float(value), "hip": float(value)}
        return value

    def for_zone(self, zone: str) -> float:
        return float(getattr(self, zone))


class GarmentSpec(BaseModel):
    """Stage 1 output: the single source of truth for stages 2-5."""

    model_config = ConfigDict(extra="forbid")

    category: str = Field(description='"shirt", "dress", "trousers", ...')
    silhouette: str = Field(default="regular", description='e.g. "fitted", "oversized"')
    neckline: str = Field(default="crew", description='e.g. "crew", "v-neck", "shirt collar"')
    sleeve: str = Field(default="long", description='e.g. "long", "short", "sleeveless"')
    length: str = Field(default="regular", description='Garment length, e.g. "72cm", "cropped"')
    ease_cm: EaseSpec = Field(default_factory=EaseSpec)
    size: str = Field(default="M")
    measurements_cm: Measurements
    fabric_gsm: int = Field(default=160, ge=20, le=1200)
    stretch_pct: float = Field(default=0.0, ge=0, le=100)
    material_type: MaterialType = MaterialType.cotton
    seam_allowance_cm: float = Field(default=1.0, ge=0.0, le=5.0)
    stitch_type: StitchType = StitchType.lockstitch

    @field_validator("size")
    @classmethod
    def _normalize_size(cls, value: str) -> str:
        return str(value).strip()

    @field_validator("category")
    @classmethod
    def _normalize_category(cls, value: str) -> str:
        return _slug(value)

    @field_validator("length", mode="before")
    @classmethod
    def _normalize_length(cls, value: Any) -> str:
        """``104`` and ``104.0`` become ``"104cm"`` so the key stays a string."""
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return f"{float(value):g}cm"
        return str(value).strip()

    @field_validator("neckline", "sleeve", "silhouette")
    @classmethod
    def _normalize_text(cls, value: str) -> str:
        return str(value).strip().lower()

    @model_validator(mode="after")
    def _sanity(self) -> GarmentSpec:
        if self.measurements_cm.waist > self.measurements_cm.chest + 25:
            raise ValueError("waist measurement exceeds chest by more than 25 cm")
        return self

    # ---- helpers -------------------------------------------------------
    def warnings(self) -> list[str]:
        """Non-fatal spec observations surfaced by Stage 1 and the orchestrator."""
        out: list[str] = []
        if self.material_type is MaterialType.knit and self.stretch_pct == 0:
            out.append("knit fabric declared with 0% stretch; physics will be woven-like")
        if self.length_cm() is None and self.category in {"dress", "coat"}:
            out.append(f"non-numeric length {self.length!r}; block generator uses a default")
        return out


    def length_cm(self) -> float | None:
        """Parse ``length`` into cm when it is numeric, else ``None``."""
        match = re.search(r"(-?\d+(?:\.\d+)?)\s*(cm|mm|in)?", self.length)
        if not match:
            return None
        value = float(match.group(1))
        unit = (match.group(2) or "cm").lower()
        return {"cm": value, "mm": value / 10.0, "in": value * 2.54}[unit]

    def spec_hash(self) -> str:
        payload = json.dumps(self.model_dump(mode="json"), sort_keys=True).encode()
        return hashlib.sha256(payload).hexdigest()[:16]

    def to_json(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.model_dump(mode="json"), indent=2, sort_keys=False) + "\n",
            encoding="utf-8",
        )
        return target

    @classmethod
    def from_json(cls, path: str | Path) -> GarmentSpec:
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))

    @classmethod
    def from_mapping(cls, data: Mapping[str, Any]) -> GarmentSpec:
        """Validate loose dict/list output, inferring measurements from size."""
        payload = dict(data)
        if not payload.get("measurements_cm"):
            payload["measurements_cm"] = Measurements.from_size(
                str(payload.get("size", "M"))
            ).model_dump()
        return cls.model_validate(payload)


class StitchPair(BaseModel):
    """One seam: two panel edges joined with a stitch type.

    ``flip`` reverses the direction of ``edge_b`` so that the two runs of
    stitches travel the same way along the seam (required for correct sewing
    springs and for seam-length comparison).
    """

    model_config = ConfigDict(extra="forbid")

    edge_a: str
    edge_b: str
    stitch: StitchType = StitchType.lockstitch
    flip: bool = False
    #: Extension over the base contract: seam ease in mm that Stage 3 tolerates
    #: for this pair (e.g. a set-in sleeve cap legitimately has 10-15 mm ease).
    ease_mm: float = Field(default=0.0, ge=0.0, le=60.0)

    @field_validator("edge_a", "edge_b")
    @classmethod
    def _check_ref(cls, value: str) -> str:
        cleaned = re.sub(r"\s*:\s*", ":", str(value).strip())
        if not EDGE_REF_PATTERN.match(cleaned):
            raise ValueError(
                f"edge reference must look like 'panel_id:edge_id', got {value!r}"
            )
        return cleaned

    @model_validator(mode="after")
    def _no_self_pair(self) -> StitchPair:
        if self.edge_a == self.edge_b:
            raise ValueError(f"cannot sew edge {self.edge_a!r} to itself")
        return self

    @staticmethod
    def split_ref(ref: str) -> tuple[str, str]:
        match = EDGE_REF_PATTERN.match(ref)
        if not match:
            raise ValueError(f"not an edge reference: {ref!r}")
        return match.group("panel"), match.group("edge")


class StitchGraph(BaseModel):
    """Stage 2 output: the sewing graph (``stitch_pairs.json``)."""

    model_config = ConfigDict(extra="forbid")

    pairs: list[StitchPair] = Field(default_factory=list)
    notes: str | None = None

    @model_validator(mode="after")
    def _no_duplicate_pairs(self) -> StitchGraph:
        seen: set[frozenset[str]] = set()
        for pair in self.pairs:
            key = frozenset((pair.edge_a, pair.edge_b))
            if key in seen:
                raise ValueError(f"duplicate seam between {pair.edge_a} and {pair.edge_b}")
            seen.add(key)
        return self

    # ---- helpers -------------------------------------------------------
    def edges(self) -> set[str]:
        out: set[str] = set()
        for pair in self.pairs:
            out.add(pair.edge_a)
            out.add(pair.edge_b)
        return out

    def to_json(self, path: str | Path) -> Path:
        target = Path(path)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(
            json.dumps(self.model_dump(mode="json"), indent=2) + "\n", encoding="utf-8"
        )
        return target

    @classmethod
    def from_json(cls, path: str | Path) -> StitchGraph:
        return cls.model_validate_json(Path(path).read_text(encoding="utf-8"))
