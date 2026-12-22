"""Sprint 5: Output 3, the ramp walk — cuts, cache metadata, blank-frame gates, stitching."""

from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import numpy as np
import pytest

SERVER = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SERVER))

from fitme.blender import walk  # noqa: E402
from fitme import job as jobmod  # noqa: E402
from fitme import worker  # noqa: E402


def test_cuts_match_the_plan():
    assert [c.name for c in walk.CUTS] == [
        "front", "three_quarter", "side_profile", "rear_walk_away"]
    front, _, side, rear = walk.CUTS
    assert front.mode == "dolly" and front.offset[0] > 0  # ahead, she walks toward it
    assert side.offset[1] < 0 and abs(side.offset[0]) < 1  # profile: to the side
    assert rear.mode == "static" and rear.offset[0] < 0  # behind: she walks away
    assert sum(c.share for c in walk.CUTS) == pytest.approx(1.0)


def test_cut_plan_partitions_everything():
    plan = walk.cut_plan(240)
    assert [s.cut.name for s in plan] == [c.name for c in walk.CUTS]
    assert plan[0].first == 0 and plan[-1].last == 240
    for a, b in zip(plan, plan[1:]):
        assert a.last == b.first  # no gaps, no overlaps
    assert all(s.last > s.first for s in plan)
    with pytest.raises(ValueError):
        walk.cut_plan(3)


def test_cache_frame_maps_video_to_cache():
    assert walk.cache_frame(0, 1, 24) == 0
    assert walk.cache_frame(10, 1, 24) == 10
    assert walk.cache_frame(10, 2, 24) == 20  # 12 fps video samples every other frame
    assert walk.cache_frame(10, 3, 24) == 30  # 8 fps video


def test_cache_meta_round_trip(tmp_path):
    cloths = [SimpleNamespace(name="dress", faces=np.zeros((2, 4), dtype=np.int32)),
              SimpleNamespace(name="belt", faces=np.zeros((1, 4), dtype=np.int32))]
    gait = SimpleNamespace(fps=24)
    report = {"first_time": 2.5, "frames": 288, "complete": True}
    walk.save_meta(tmp_path, cloths, gait, report)
    meta = walk.load_meta(tmp_path)
    assert meta["first_time"] == 2.5 and meta["frames"] == 288
    assert meta["gait_fps"] == 24 and meta["names"] == ["dress", "belt"]
    faces = walk.load_faces(tmp_path)
    assert set(faces) == {"dress", "belt"}


def test_blank_check_gates_corrupt_frames(tmp_path):
    from PIL import Image

    blank = tmp_path / "blank.png"
    Image.new("L", (64, 64), 128).save(blank)
    black = tmp_path / "black.png"
    Image.new("L", (64, 64), 0).save(black)
    rng = np.random.default_rng(0)
    noise = tmp_path / "noise.png"
    Image.fromarray(rng.integers(0, 255, (64, 64), dtype=np.uint8)).save(noise)
    missing = tmp_path / "missing.png"
    assert walk.blank_check([blank, black, missing]) == [str(blank), str(black), str(missing)]
    assert walk.blank_check([noise]) == []


def test_stitch_makes_a_video(tmp_path):
    pytest.importorskip("imageio_ffmpeg")
    from PIL import Image

    rng = np.random.default_rng(1)
    for i in range(4):
        Image.fromarray(rng.integers(0, 255, (64, 64, 3), dtype=np.uint8)).save(
            tmp_path / f"f_{i:06d}.png")
    out = walk.stitch(tmp_path, 2, tmp_path / "out.mp4")
    assert out.exists() and out.stat().st_size > 1024
    with pytest.raises(RuntimeError):
        walk.stitch(tmp_path / "empty", 2, tmp_path / "never.mp4")


def walk_job(template: str, folder: Path) -> dict:
    return {
        "schema_version": "1.0",
        "identifiers": {"job_id": f"walk-{template}", "template": template,
                        "avatar_id": "demo", "outfit_id": "shirt", "variant": "Regular"},
        "geometry_inputs": {"body": str(folder / "body.npz"), "cut": ["wearer"],
                            "spec": {"id": "shirt"}},
        "simulation_controls": {"cloth_substeps": 10, "collision_margin": 0.003,
                                "max_retries": 2},
        "render_controls": {"engine": "auto", "resolution": [1920, 1080], "pixels": 900,
                            "samples": 8},
        "walk_controls": {"seconds": 60, "every": 2, "cache": str(folder / "cache")},
        "outputs_and_telemetry": {"folder": str(folder), "video": "output3.mp4",
                                  "telemetry": "telemetry.json"},
    }


def test_walk_jobs_validate_and_split(tmp_path):
    for template in ("walk_bake", "walk_render"):
        j = jobmod.Job.model_validate(walk_job(template, tmp_path))
        module, legacy = jobmod.split(j)
        assert module == "fitme.blender.walk"
        assert legacy["phase"] == ("bake" if template == "walk_bake" else "render")
        assert legacy["cache"] == str(tmp_path / "cache")
        if template == "walk_bake":
            assert legacy["seconds"] == 60
        else:
            assert legacy["video"] == "output3.mp4" and legacy["every"] == 2


def test_walk_faults_mark_the_job(tmp_path):
    check = {"faults": ["3 blank frames"], "engine": "CYCLES", "frames": 288, "fps": 12,
             "seconds": 24.0, "video": "out.mp4",
             "series": [{"time_s": 1.0, "cut": "front",
                         "bbox_m": {"min": [0, 0, 0], "max": [1, 1, 2]}}]}
    status, faults = worker.status_of("walk_render", check)
    assert status == "needs_review" and faults == ["3 blank frames"]
    status, _ = worker.status_of("walk_render", {"faults": []})
    assert status == "passed"

    j = jobmod.Job.model_validate(walk_job("walk_render", tmp_path))
    tele = worker.telemetry(j, check, status, faults, 12.0)
    assert tele["render"]["frames"] == 288 and tele["render"]["video"] == "out.mp4"
    assert tele["keyframe_samples"][0]["cut"] == "front"  # the walk ships a series


def test_walk_video_cli_help():
    r = subprocess.run([sys.executable, str(SERVER / "tools" / "walk_video.py"), "--help"],
                       capture_output=True, text=True, cwd=SERVER)
    assert r.returncode == 0 and "--seconds" in r.stdout and "--render-only" in r.stdout
