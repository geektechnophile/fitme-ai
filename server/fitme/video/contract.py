"""The mobile input contract: one video, one height, one body base.

Everything the phone must send before any pixel is looked at. Heights come in
centimetres or inches — the phone's locale decides, the contract records which.

The capture itself follows the classic tape-and-camera setup: stand front-facing in
a scarecrow stance (arms slightly away from the body) against a plain contrasting
wall, head to toe in frame, then turn slowly once at constant speed.
"""

from __future__ import annotations

from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

from fitme.video import SCHEMA


class Capture(BaseModel):
    """What the app uploads for one shopper capture (task 2.1)."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = SCHEMA
    video: str  # the 360° turn capture: MP4 or MOV
    height: float = Field(gt=0, le=250)  # how tall the shopper says they are
    height_unit: str = "cm"  # "cm" or "in"
    weight: float | None = Field(None, gt=0, le=300)  # kilograms; shapes the body when given
    body_base: str  # "male" or "female": which body family to fit
    age: float | None = Field(None, ge=0, le=80)
    user_id: str | None = None

    @field_validator("height_unit")
    @classmethod
    def units(cls, v: str) -> str:
        v = v.lower()
        if v not in ("cm", "in"):
            raise ValueError('height_unit must be "cm" or "in"')
        return v

    @field_validator("body_base")
    @classmethod
    def base(cls, v: str) -> str:
        v = v.lower()
        if v not in ("male", "female"):
            raise ValueError('body_base must be "male" or "female"')
        return v

    @field_validator("video")
    @classmethod
    def watchable(cls, v: str) -> str:
        if Path(v).suffix.lower() not in (".mp4", ".mov", ".m4v"):
            raise ValueError("the capture must be an MP4 or MOV")
        return v

    @property
    def height_m(self) -> float:
        return self.height * 0.0254 if self.height_unit == "in" else self.height / 100

    def check_file(self) -> "Capture":
        """Filesystem checks that need the real world, kept out of validation."""
        if not Path(self.video).is_file():
            raise ValueError(f"{self.video} does not exist")
        if Path(self.video).stat().st_size < 4096:
            raise ValueError(f"{self.video} is too small to be a video")
        if not 0.45 <= self.height_m <= 2.3:
            raise ValueError("the height must be between 45 cm and 230 cm")
        return self
