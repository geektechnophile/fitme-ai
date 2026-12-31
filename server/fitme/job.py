"""The job specification: one validated JSON document per worker run.

Everything the server, the phone app and the language-model agent ever ask Blender to do goes
through this schema — identifiers, geometry inputs, fit controls, simulation controls, render
controls, and where to write outputs and telemetry. `split()` turns a job into the module to run
and the arguments that module's template expects.

Example, a studio test frame:

    {
      "schema_version": "1.0",
      "identifiers": {"job_id": "test-1", "template": "studio_render"},
      "geometry_inputs": {"body": "avatars/sample/body.npz"},
      "render_controls": {"engine": "auto", "resolution": [1920, 1080], "samples": 12},
      "outputs_and_telemetry": {"folder": "jobs/test-1", "frame": "frame.png",
                                "report": "check.json", "telemetry": "telemetry.json"}
    }
"""

from __future__ import annotations

import json
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, field_validator

JOB_SCHEMA = "1.0"
TEMPLATES = ("avatar_build", "garment_validate", "outfit_fit", "studio_render",
             "walk_bake", "walk_render")


class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Identifiers(Strict):
    job_id: str = Field(min_length=1, max_length=120)
    template: str
    avatar_id: str | None = None
    outfit_id: str | None = None
    variant: str = ""

    @field_validator("template")
    @classmethod
    def known(cls, v: str) -> str:
        if v not in TEMPLATES:
            raise ValueError(f"template must be one of {', '.join(TEMPLATES)}")
        return v


class GeometryInputs(Strict):
    body: str  # the body.npz every job dresses, poses or measures
    cut: list[str] = []  # what each piece is cut for: the size mannequin or the wearer, again
    spec: dict | None = None  # a GarmentSpec, for jobs that dress
    ease: dict[str, float] | None = None  # metres per part, from the fit — the walk wears the fitted garment
    fit_mode: str | None = None  # the fit's mode (auto_size_tier / custom_tailored)
    ease_boost_cm: float = Field(0.0, ge=0, le=12)  # extra room per part when a tight garment tore
    levels: dict[str, float] | None = None  # where the tape measurements sit, for avatar_build
    textures: dict[str, str] | None = None  # skin pictures for avatar_build: colour and surface
    person: dict | None = None  # a fitme.avatar.Person as JSON: build the body from it (avatar_build)
    skin: str | None = None  # skin hex colour for the person-built avatar

    @field_validator("fit_mode")
    @classmethod
    def known_fit_mode(cls, v: str | None) -> str | None:
        if v is not None and v not in ("auto_size_tier", "custom_tailored"):
            raise ValueError("fit_mode must be auto_size_tier or custom_tailored")
        return v


class FitControls(Strict):
    mode: str = "auto_size_tier"  # or custom_tailored
    ease: dict[str, float] | None = None  # metres per part, for custom tailoring
    plan: dict | None = None  # FitPlan.to_dict(), the sizes already chosen

    @field_validator("mode")
    @classmethod
    def known(cls, v: str) -> str:
        if v not in ("auto_size_tier", "custom_tailored"):
            raise ValueError("mode must be auto_size_tier or custom_tailored")
        return v


class SimulationControls(Strict):
    # None = "the template decides": the walk bakes previews at quality 5 and full
    # walks at 10 (the agent's ladder still bumps it when a bake explodes). An
    # explicit value always wins.
    cloth_substeps: int | None = Field(None, ge=4, le=40)
    collision_margin: float = Field(0.003, gt=0, le=0.02)
    collision_quality: int = Field(2, ge=2, le=8)   # contact solves per step
    air: float = Field(2.0, gt=0, le=6)             # thick air damps tight garments
    ramp_scale: float = Field(1.0, gt=0, le=2.5)    # gentler walk ramp-up
    max_retries: int = Field(2, ge=0, le=2)


class RenderControls(Strict):
    engine: str = "auto"  # auto | eevee | cycles_optix | cycles
    resolution: tuple[int, int] = (1920, 1080)  # for full frames
    pixels: int = Field(900, ge=16, le=8192)  # width of gallery-style pictures
    samples: int = Field(12, ge=1, le=4096)

    @field_validator("engine")
    @classmethod
    def known(cls, v: str) -> str:
        if v not in ("auto", "eevee", "cycles_optix", "cycles"):
            raise ValueError("engine must be auto, eevee, cycles_optix or cycles")
        return v


class WalkControls(Strict):
    seconds: float = Field(60.0, gt=0, le=600)  # video length; the bake adds its lead-in
    every: int = Field(2, ge=1, le=24)  # render every Nth cache frame (cache runs at 24 fps)
    cache: str | None = None  # walk_bake writes here, walk_render reads; default <folder>/cache
    repair: dict | None = None  # agent self-heal: frame_spans to re-render + distance_scale/exposure_ev
    time_budget_s: float = Field(0.0, ge=0, le=7200)  # whole-stage bake budget; 0 = auto by length
    render_budget_s: float = Field(0.0, ge=0, le=3600)  # walk render wall-clock budget; 0 = 3 minutes
    stage: dict | None = None  # the cached ramp-walk stage: id, name, params (fitme.rampwalk)
    walk_type: str | None = None  # the selected walk category, e.g. 'adult_female'
    walk_style: dict | None = None  # the cached, resolved gait style of a built walk type
    cloth_profile: dict | None = None  # the category's cloth dynamics scales (fitme.rampwalk)
    breeze: float = Field(0.0, ge=0, le=1)  # the stage's open-air wind for the cloth sim


class OutputsAndTelemetry(Strict):
    folder: str  # everything is written inside this folder
    output: str | None = None  # the dressed avatar .glb
    frame: str | None = None  # a rendered picture
    thumbnail: str | None = None
    pattern: str | None = None
    report: str | None = None  # the template's own check.json
    fit_report: str | None = None  # fit_reconciliation_report.json
    video: str | None = None  # Output 3, the stitched walk .mp4
    telemetry: str | None = None  # where the worker writes telemetry.json


class Job(Strict):
    schema_version: str = JOB_SCHEMA
    identifiers: Identifiers
    geometry_inputs: GeometryInputs
    fit_controls: FitControls = FitControls()
    simulation_controls: SimulationControls = SimulationControls()
    render_controls: RenderControls = RenderControls()
    walk_controls: WalkControls = WalkControls()
    outputs_and_telemetry: OutputsAndTelemetry

    @field_validator("schema_version")
    @classmethod
    def this_version(cls, v: str) -> str:
        if v != JOB_SCHEMA:
            raise ValueError(f"this worker speaks schema {JOB_SCHEMA}, not {v}")
        return v

    @classmethod
    def load(cls, path: Path | str) -> Job:
        return cls.model_validate(json.loads(Path(path).read_text()))


def split(job: Job) -> tuple[str, dict]:
    """The module to run and the arguments its template expects."""
    g, s, f, o = (job.geometry_inputs, job.simulation_controls, job.render_controls,
                  job.outputs_and_telemetry)
    name = job.identifiers.template
    common = {"body": g.body, "folder": o.folder, "report": o.report}
    if name == "avatar_build":
        if g.person is not None:
            # Person mode (decomposition Phase 5): no prebuilt body.npz — the
            # fitme.avatar_job template builds the body, then runs the same
            # Blender export the prebuilt path uses.
            return "fitme.avatar_job", {
                "person": g.person, "skin": g.skin,
                "avatar_id": job.identifiers.avatar_id or job.identifiers.job_id,
                "folder": o.folder, "output": o.output or "avatar.glb",
                "report": o.report or "check.json"}
        return "fitme.blender.avatar", {
            "avatar_id": job.identifiers.avatar_id or job.identifiers.job_id, "body": g.body,
            "levels": g.levels, "colour": (g.textures or {}).get("colour"),
            "surface": (g.textures or {}).get("surface"), "output": o.output,
            "report": o.report}
    if name == "garment_validate":
        return "fitme.blender.garment", common | {
            "spec": g.spec, "cloth_substeps": s.cloth_substeps or 10,
            "collision_margin": s.collision_margin, "max_retries": s.max_retries,
            "pixels": f.pixels, "samples": f.samples}
    if name == "outfit_fit":
        return "fitme.blender.fitting", common | {
            "spec": g.spec, "cut": g.cut, "ease": job.fit_controls.ease,
            "plan": job.fit_controls.plan or {"mode": job.fit_controls.mode, "sizes": []},
            "fit_report": o.fit_report, "output": o.output,
            "cloth_substeps": s.cloth_substeps or 10, "collision_margin": s.collision_margin,
            "max_retries": s.max_retries, "pixels": f.pixels, "samples": f.samples}
    w = job.walk_controls
    if name == "walk_bake":
        # the stage's open-air breeze reaches the cloth even when only the stage rides along
        breeze = w.breeze or float(((w.stage or {}).get("params") or {}).get("breeze") or 0)
        return "fitme.blender.walk", common | {
            "phase": "bake", "spec": g.spec, "cut": g.cut,
            "ease": g.ease, "fit_mode": g.fit_mode, "ease_boost_cm": g.ease_boost_cm,
            "seconds": w.seconds, "cache": w.cache or str(Path(o.folder) / "cache"),
            "time_budget_s": w.time_budget_s,
            "stage": w.stage, "walk_type": w.walk_type, "walk_style": w.walk_style,
            "cloth_profile": w.cloth_profile, "breeze": breeze,
            "cloth_substeps": s.cloth_substeps, "collision_margin": s.collision_margin,
            "collision_quality": s.collision_quality, "air": s.air,
            "ramp_scale": s.ramp_scale, "max_retries": s.max_retries}
    if name == "walk_render":
        return "fitme.blender.walk", common | {
            "phase": "render", "cache": w.cache or str(Path(o.folder) / "cache"),
            "spec": g.spec,
            "every": w.every, "video": o.video, "engine": f.engine,
            "width": f.resolution[0], "height": f.resolution[1], "samples": f.samples,
            "stage": w.stage, "walk_type": w.walk_type, "walk_style": w.walk_style,
            "render_repair": w.repair, "render_budget_s": w.render_budget_s}
    return "fitme.blender.render", common | {
        "frame": o.frame, "engine": f.engine, "width": f.resolution[0],
        "height": f.resolution[1], "samples": f.samples}
