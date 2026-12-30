"""Golden contracts for the decomposition (Phase 0).

These lock the seams that later phases move code across without changing wire
behaviour: the Job schema + split() template routing, the worker's exit-code
folding, the readiness/light-probe split, and the honest video-ML status.
Heavy engines (bpy/torch) are never imported here.
"""

from __future__ import annotations

import json

import pytest

from fitme.job import JOB_SCHEMA, Job, split
from fitme.server import runtime


def job_dict(template="studio_render", **over):
    out = {"schema_version": JOB_SCHEMA,
           "identifiers": {"job_id": "golden-1", "template": template},
           "geometry_inputs": {"body": "body.npz"},
           "outputs_and_telemetry": {"folder": "jobs/golden-1", "report": "check.json",
                                     "telemetry": "telemetry.json"}}
    out.update(over)
    return out


TEMPLATE_MODULES = {
    "avatar_build": "fitme.blender.avatar",
    "garment_validate": "fitme.blender.garment",
    "outfit_fit": "fitme.blender.fitting",
    "walk_bake": "fitme.blender.walk",
    "walk_render": "fitme.blender.walk",
    "studio_render": "fitme.blender.render",
}


@pytest.mark.parametrize("template,module", TEMPLATE_MODULES.items())
def test_every_template_routes_to_its_module(template, module):
    job = Job.model_validate(job_dict(
        template,
        geometry_inputs={"body": "b.npz", "spec": {"name": "T", "pieces": []},
                         "levels": {"chest": 1.0}, "textures": {"colour": "c.png"}},
        outputs_and_telemetry={"folder": "f", "report": "r.json", "output": "o.glb",
                               "frame": "fr.png", "video": "v.mp4"}))
    routed, legacy = split(job)
    assert routed == module
    assert legacy["report"] == "r.json"
    if template != "avatar_build":  # avatar_build's template takes no folder argument
        assert legacy["folder"] == "f"


def test_walk_phases_are_part_of_the_contract():
    _, bake = split(Job.model_validate(job_dict("walk_bake")))
    _, render = split(Job.model_validate(job_dict("walk_render")))
    assert bake["phase"] == "bake" and render["phase"] == "render"
    # bake writes the cache the render reads: same default location both sides.
    assert bake["cache"] == render["cache"] == "jobs/golden-1/cache"


def test_job_json_round_trips_through_disk(tmp_path):
    path = tmp_path / "job.json"
    path.write_text(json.dumps(job_dict("outfit_fit")))
    job = Job.load(path)
    assert job.identifiers.template == "outfit_fit"
    assert Job.model_validate(job.model_dump(mode="json")) == job


def test_worker_exit_code_folding_is_the_review_contract(tmp_path):
    from fitme.worker import fold_report, status_of

    report = tmp_path / "check.json"
    report.write_text(json.dumps({"attempts": [{"faults": ["tore"]}], "used": 0}))
    # Code 3 ("a person should look") with faults is a completed review, not a break.
    code, _check, status, faults = fold_report(3, "", "outfit_fit", report)
    assert (code, status) == (3, "needs_review") and faults == ["tore"]
    # A missing check file on a non-zero exit is a genuine break.
    code, _check, status, _faults = fold_report(1, "boom", "outfit_fit", tmp_path / "none.json")
    assert (code, status) == (1, "broke")
    assert status_of("outfit_fit", {"attempts": [{"faults": []}], "used": 0})[0] == "passed"


def test_probe_cached_serves_the_second_call_from_memory(monkeypatch):
    calls = []
    monkeypatch.setattr(runtime, "probe", lambda root=None: calls.append(root) or {"python": "x"})
    runtime._clear_probe_cache()
    first = runtime.probe_cached(ttl=60)
    second = runtime.probe_cached(ttl=60)
    assert first["cached"] is False and second["cached"] is True
    assert len(calls) == 1
    runtime.probe_cached(ttl=0)  # ttl=0 disables the cache entirely
    assert len(calls) == 2
    runtime._clear_probe_cache()


def test_video_ml_status_is_honest_about_degradation(monkeypatch):
    monkeypatch.setattr(runtime, "_module_present", lambda name: False)
    monkeypatch.setattr(runtime, "_yolo_weights", lambda: None)
    monkeypatch.setattr(runtime, "_sam_weights", lambda: None)
    status = runtime.video_ml_status()
    assert status["method"] == "silhouette" and status["degraded"] is True

    monkeypatch.setattr(runtime, "_yolo_weights", lambda: "yolo11n-pose.pt")
    monkeypatch.setattr(runtime, "_module_present", lambda name: name == "ultralytics")
    status = runtime.video_ml_status()
    assert status["method"] == "yolo11n-pose" and status["degraded"] is False


def test_ready_is_light_and_health_unchanged(tmp_path):
    from fitme.server.api import App
    from fitme.server.db import Database
    from fitme.server.storage import DataRoot

    app = App(Database(tmp_path / "app.db"), DataRoot(tmp_path / "data"), queue=None)
    ready = app.dispatch("GET", "/api/ready", {}, b"")
    assert ready.status == 200
    body = json.loads(ready.body)
    assert body["ready"] is True and body["database"] == "ok"
    health = app.dispatch("GET", "/api/health", {}, b"")
    assert health.status == 200 and json.loads(health.body)["ok"] is True
