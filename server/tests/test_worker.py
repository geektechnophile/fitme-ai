"""The JSON job contract and the headless worker.

The last test is the definition of done: a test job.json launches headless Blender, renders a
clean frame, writes telemetry and exits cleanly. It takes about half a minute.
"""

import json

import pytest
from pydantic import ValidationError

from fitme.job import JOB_SCHEMA, Job, split
from fitme.worker import bounding_box_check, main


def job(**over):
    out = {"schema_version": "1.0",
           "identifiers": {"job_id": "test-1", "template": "studio_render"},
           "geometry_inputs": {"body": "body.npz"},
           "render_controls": {"engine": "auto", "resolution": [640, 480], "samples": 4},
           "outputs_and_telemetry": {"folder": "jobs/test-1", "frame": "frame.png",
                                     "report": "check.json", "telemetry": "telemetry.json"}}
    for k, v in over.items():
        out[k] = v
    return out


def test_schema_takes_the_six_sections_and_round_trips():
    j = Job.model_validate(job())
    assert j.schema_version == JOB_SCHEMA
    assert Job.model_validate(j.model_dump()) == j


def test_schema_refuses_what_it_does_not_speak():
    with pytest.raises(ValidationError):
        Job.model_validate(job(surprise=1))  # extra="forbid"
    with pytest.raises(ValidationError):
        Job.model_validate(job(identifiers={"job_id": "x", "template": "dance"}))
    with pytest.raises(ValidationError):
        Job.model_validate(job(schema_version="0.9"))
    with pytest.raises(ValidationError):
        Job.model_validate(job(render_controls={"engine": "unreal"}))
    with pytest.raises(ValidationError):
        Job.model_validate({"schema_version": "1.0",
                            "identifiers": {"job_id": "x", "template": "studio_render"}})


def test_split_hands_each_template_what_it_reads():
    module, legacy = split(Job.model_validate(job()))
    assert module == "fitme.blender.render"
    assert set(legacy) == {"body", "folder", "report", "frame", "engine", "width", "height",
                           "samples"}
    module, legacy = split(Job.model_validate(job(
        identifiers={"job_id": "x", "template": "garment_validate"},
        geometry_inputs={"body": "b.npz", "spec": {"name": "T", "pieces": []}})))
    assert module == "fitme.blender.garment"
    assert set(legacy) == {"spec", "body", "folder", "report", "cloth_substeps",
                           "collision_margin", "max_retries", "pixels", "samples"}
    module, legacy = split(Job.model_validate(job(
        identifiers={"job_id": "x", "template": "outfit_fit"},
        geometry_inputs={"body": "b.npz", "cut": ["c.npz"], "spec": {"name": "T", "pieces": []}},
        fit_controls={"mode": "custom_tailored", "ease": {"chest": 0.02}, "plan": {"sizes": []}},
        outputs_and_telemetry={"folder": "f", "report": "r.json", "fit_report": "fr.json",
                               "output": "o.glb"})))
    assert module == "fitme.blender.fitting"
    assert set(legacy) == {"spec", "body", "cut", "ease", "plan", "folder", "report",
                           "fit_report", "output", "cloth_substeps", "collision_margin",
                           "max_retries", "pixels", "samples"}
    module, legacy = split(Job.model_validate(job(
        identifiers={"job_id": "x", "template": "avatar_build"},
        geometry_inputs={"body": "b.npz", "levels": {"chest": 1.2},
                         "textures": {"colour": "c.png", "surface": "s.png"}},
        outputs_and_telemetry={"folder": "f", "report": "r.json", "output": "a.glb"})))
    assert module == "fitme.blender.avatar"
    assert set(legacy) == {"avatar_id", "body", "levels", "colour", "surface", "output", "report"}


def test_walk_bake_chooses_its_own_cloth_quality():
    """The schema used to fill in quality 10 for everyone, so a 15-second preview
    baked at full quality and took twice as long as it needed to. Now only an
    explicitly requested quality is passed on — otherwise the walk decides by
    length (5 for previews, 10 for full walks)."""
    walk_bake = dict(identifiers={"job_id": "x", "template": "walk_bake"},
                     geometry_inputs={"body": "b.npz", "spec": {"name": "T", "pieces": []}},
                     walk_controls={"seconds": 15},
                     outputs_and_telemetry={"folder": "f", "report": "r.json"})
    _, legacy = split(Job.model_validate(job(**walk_bake)))
    assert legacy.get("cloth_substeps") is None     # the walk picks: 5 for 15 s
    _, legacy = split(Job.model_validate(job(**walk_bake,
                                             simulation_controls={"cloth_substeps": 6})))
    assert legacy["cloth_substeps"] == 6            # an explicit value always wins
    _, legacy = split(Job.model_validate(job(
        identifiers={"job_id": "x", "template": "garment_validate"},
        geometry_inputs={"body": "b.npz", "spec": {"name": "T", "pieces": []}})))
    assert legacy["cloth_substeps"] == 10           # the fitting templates keep their default


def test_bounding_box_check():
    standing = bounding_box_check([0, 0, 0], [1.6, 0.4, 1.62], 1.62)
    assert standing["passed"]
    assert not bounding_box_check([0, 0, -2.0], [1.6, 0.4, 1.62], 1.62)["passed"]  # underground
    assert not bounding_box_check([0, 0, 5.0], [1.6, 0.4, 6.6], 1.62)["passed"]  # flying
    assert not bounding_box_check([-30, -2, 0], [30, 2, 1.62], 1.62)["passed"]  # a mile wide


def test_worker_refuses_a_bad_job(tmp_path, capsys):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"schema_version": "1.0"}))
    assert main([str(bad)]) == 2
    assert "refused" in capsys.readouterr().err
    good = tmp_path / "good.json"
    good.write_text(json.dumps(job(outputs_and_telemetry={"folder": str(tmp_path / "j")})))
    assert main(["--check", str(good)]) == 0
    assert "fitme.blender.render" in capsys.readouterr().out


def test_studio_render_writes_a_clean_frame_and_telemetry(tmp_path):
    """The definition of done: a test job launches headless Blender, renders, telemeters."""
    import numpy as np

    from fitme.body.sizes import mannequin
    body_path = tmp_path / "body.npz"
    mannequin("young_adults", "male", "M").save(body_path)
    folder = tmp_path / "jobs/test-1"
    job_path = tmp_path / "job.json"
    job_path.write_text(json.dumps(job(
        geometry_inputs={"body": str(body_path)},
        outputs_and_telemetry={"folder": str(folder), "frame": "frame.png",
                               "report": "check.json", "telemetry": "telemetry.json"})))
    assert main([str(job_path)]) == 0
    assert (folder / "frame.png").read_bytes()[:4] == b"\x89PNG"
    t = json.loads((folder / "telemetry.json").read_text())
    assert t["status"] == "passed" and t["exit_code"] == 0
    assert t["background"] is True  # headless Blender, as the contract asks
    assert t["clipping_vertex_count"] == 0
    assert t["bounding_box_check"]["passed"]
    assert len(t["keyframe_samples"]) == 1
    assert t["render"]["engine"] == "CYCLES" and t["render"]["device"] == "CPU"  # no card here
    check = json.loads((folder / "check.json").read_text())
    assert check["scene_template"].startswith("studio_ramp_1m")
    assert 1.5 < check["bbox"]["max"][2] < 2.05  # a mannequin stands about this tall
    assert np.all(np.array(check["bbox"]["max"]) > np.array(check["bbox"]["min"]))


def test_worker_forwards_template_events_live(tmp_path, capsys, monkeypatch):
    """The template prints `EVENT {…}` progress; the worker must pass it on as it
    arrives — before this, frame-level progress was printed and then thrown away."""
    import fitme.worker as worker_mod

    (tmp_path / "fake_tpl.py").write_text(
        "import json\n"
        "from pathlib import Path\n"
        "print('not an event')\n"
        "print('EVENT ' + json.dumps({'status': 'PROGRESS', 'stage': 'walk_render',"
        " 'detail': 'rendering frame 3 of 9 (front)'}))\n"
        "Path(r'" + str(tmp_path / "check.json") + "').write_text(json.dumps({'faults': []}))\n")
    monkeypatch.setattr(worker_mod, "SERVER", str(tmp_path))  # so `python -m fake_tpl` finds it
    monkeypatch.setattr(worker_mod, "split",
                        lambda j: ("fake_tpl", {"body": "b.npz", "folder": str(tmp_path),
                                              "report": str(tmp_path / "check.json")}))
    job_path = tmp_path / "job.json"
    job_path.write_text(json.dumps(job(outputs_and_telemetry={"folder": str(tmp_path)})))
    assert worker_mod.main([str(job_path)]) == 0
    out = capsys.readouterr().out
    assert "rendering frame 3 of 9 (front)" in out   # forwarded as the template printed it
    assert "not an event" not in out                  # ordinary output stays internal


def test_walk_jobs_carry_the_cached_stage_and_walk_type():
    """The reusable ramp-walk assets travel in the job itself, so the template stays
    dumb and a job can be replayed exactly as it ran."""
    stage = {"stage_id": "default", "name": "Default ramp stage", "params": {}}
    style = {"step": 0.385, "tempo": 1.02, "base": 0.02, "sway": 1.22, "arms": 16.8,
             "abduct": 10.1, "lift": 0.029, "counter": 2.0, "posture": 3.3,
             "head_stability": 0.9, "elbow": 21.3, "variance": 1.0, "shoulder": 1.1}
    walk_job = dict(identifiers={"job_id": "x", "template": "walk_render"},
                    geometry_inputs={"body": "b.npz", "spec": {"name": "T", "pieces": []}},
                    walk_controls={"seconds": 15, "every": 2, "stage": stage,
                                   "walk_type": "female_young_adults_ramp_walk",
                                   "walk_style": style},
                    outputs_and_telemetry={"folder": "f", "report": "r.json",
                                           "video": "v.mp4"})
    module, legacy = split(Job.model_validate(job(**walk_job)))
    assert module == "fitme.blender.walk"
    assert legacy["stage"]["stage_id"] == "default"
    assert legacy["walk_type"] == "female_young_adults_ramp_walk"
    assert legacy["walk_style"]["sway"] == 1.22


def test_walk_bake_jobs_carry_the_cloth_profile():
    """The category's cloth kinematics (owner's 24 Dec spec) ride in the bake job."""
    profile = {"mass": 1.32, "bend": 1.25, "damping": 1.55, "air": 1.35, "tension": 1.25}
    walk_job = dict(identifiers={"job_id": "x", "template": "walk_bake"},
                    geometry_inputs={"body": "b.npz", "spec": {"name": "T", "pieces": []}},
                    walk_controls={"seconds": 15, "walk_type": "adult_male",
                                   "walk_style": {"step": 0.42, "tempo": 0.94, "base": 0.03,
                                                  "sway": 0.75, "arms": 22, "abduct": 13,
                                                  "lift": 0.026, "ending": "final_pause"},
                                   "cloth_profile": profile},
                    outputs_and_telemetry={"folder": "f", "report": "r.json"})
    module, legacy = split(Job.model_validate(job(**walk_job)))
    assert module == "fitme.blender.walk" and legacy["phase"] == "bake"
    assert legacy["cloth_profile"]["mass"] == 1.32
    assert legacy["walk_style"]["ending"] == "final_pause"
    # and the render job may omit it entirely
    render = dict(identifiers={"job_id": "y", "template": "walk_render"},
                  geometry_inputs={"body": "b.npz"},
                  walk_controls={"seconds": 15},
                  outputs_and_telemetry={"folder": "f", "report": "r.json",
                                         "video": "v.mp4"})
    module, legacy = split(Job.model_validate(job(**render)))
    assert legacy["stage"] is None and legacy["walk_style"] is None


def test_walk_bake_jobs_carry_the_stage_breeze():
    """The outdoor stage's breeze reaches the cloth sim through the bake job."""
    stage = {"stage_id": "outdoor_water", "name": "Outdoor Reflective Water Stage",
             "params": {"breeze": 0.5}}
    walk_job = dict(identifiers={"job_id": "x", "template": "walk_bake"},
                    geometry_inputs={"body": "b.npz", "spec": {"name": "T", "pieces": []}},
                    walk_controls={"seconds": 15, "stage": stage},
                    outputs_and_telemetry={"folder": "f", "report": "r.json"})
    module, legacy = split(Job.model_validate(job(**walk_job)))
    assert legacy["breeze"] == 0.5
    dry = dict(identifiers={"job_id": "y", "template": "walk_bake"},
               geometry_inputs={"body": "b.npz", "spec": {"name": "T", "pieces": []}},
               walk_controls={"seconds": 15},
               outputs_and_telemetry={"folder": "f", "report": "r.json"})
    module, legacy = split(Job.model_validate(job(**dry)))
    assert legacy["breeze"] == 0.0
