"""Wire models: what the viewer sends, and what the studio sends back."""

from __future__ import annotations

import time
from typing import Any, Literal

from pydantic import BaseModel, Field, field_validator

Stage = Literal["intake", "pattern", "sewer", "critic", "publish"]
Status = Literal["queued", "running", "done", "failed"]


class JobRequest(BaseModel):
    """One garment, one run. Mirrors the steps of the console."""

    audience: str = Field(examples=["women"])
    category: str = Field(examples=["outerwear"])
    garment: str = Field(examples=["Wrap Dress"])
    size: str = Field(examples=["M"])
    fabric: str | None = None
    colorway: str | None = None
    notes: str | None = Field(default=None, description="free text passed to PatternMaker")
    image: str | None = Field(default=None, description="data: URL of a reference image")
    engine: Literal["auto", "swifttailor", "mock"] | None = None
    max_panels: int | None = Field(default=None, ge=1, le=24)

    @field_validator("audience", "category", "garment", "size")
    @classmethod
    def _stripped(cls, value: str) -> str:
        return value.strip()


class Brief(BaseModel):
    """What the intake agent decided the request means."""

    prompt: str
    negative: str
    garment: str
    category: str
    audience: str
    size: str
    fabric: str
    colourway: str | None = None
    detail: str = ""
    measurements: dict[str, float] = Field(default_factory=dict)
    max_panels: int = 8
    engine: str = "mock"


class StageEvent(BaseModel):
    stage: Stage
    status: Literal["start", "ok", "retry", "fail", "info"]
    message: str
    at: float = Field(default_factory=lambda: round(time.time(), 3))
    metrics: dict[str, Any] = Field(default_factory=dict)


class Artifact(BaseModel):
    name: str
    kind: Literal["pattern", "mesh", "geometry", "render", "doc", "bundle"]
    bytes: int
    url: str
    label: str = ""


class JobReport(BaseModel):
    id: str
    status: Status = "queued"
    engine: str = "mock"
    request: JobRequest
    brief: Brief | None = None
    stages: list[StageEvent] = Field(default_factory=list)
    artifacts: list[Artifact] = Field(default_factory=list)
    spec: dict[str, Any] | None = None
    logs: list[str] = Field(default_factory=list)
    verdict: Literal["pass", "review", "fail"] | None = None
    score: float | None = None
    notes: list[str] = Field(default_factory=list)
    error: str | None = None
    # everything needed to explain a run without asking the user to poke around:
    # the commands, their exit codes, the spec summary, the engine probe
    debug: dict[str, Any] = Field(default_factory=dict)
    cache_hit: bool = False
    created: float = Field(default_factory=lambda: round(time.time(), 3))
    finished: float | None = None
    seconds: float | None = None

    def add(self, stage: Stage, status: str, message: str, **metrics: Any) -> StageEvent:
        event = StageEvent(stage=stage, status=status, message=message, metrics=metrics)
        self.stages.append(event)
        return event


class Capabilities(BaseModel):
    engine: str
    engine_ready: bool
    engine_reason: str
    swifttailor_root: str
    python: str = ""
    device: str
    precision: str
    max_panels: int
    frames: int
    outputs: list[str]
    stages: list[str]
    commit: str = ""          # which build is answering — "did I restart?"
    # where the garment list came from and how much of it the model can draft:
    # {"count": 1648, "source": "garments.json", "error": null, "undraftable": 200}
    garments: dict[str, Any] = Field(default_factory=dict)
