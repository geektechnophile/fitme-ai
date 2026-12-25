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


def test_the_camera_frames_the_whole_avatar():
    """The ramp-walk camera must keep head and feet inside the vertical field of view.

    Aiming at the chest (0.37 * stature) put the head outside the frame on the higher
    cuts — the real run cut off side_profile and rear_walk_away and the QC pull-back
    could not fix it. Aiming at the vertical centre and framing each cut geometrically
    keeps every standard angle inside the lens.
    """
    stature = 1.72
    pixels = (1920, 1080)
    half_fov = walk.half_vertical_fov(50.0, pixels)
    assert 0.1 < half_fov < 0.25                      # ~11-14 degrees, a 50 mm lens

    def fits(offset, aim, limit):
        cam = np.asarray(offset, dtype=float)
        target = np.array([0.0, 0.0, aim]) - cam
        nt = float(np.linalg.norm(target))
        for p in (np.array([0.0, 0.0, stature]), np.array([0.0, 0.0, 0.0])):
            w = p - cam
            nw = float(np.linalg.norm(w))
            if nw < 1e-9:
                continue
            cosang = float(np.dot(target, w) / (nt * nw))
            if np.arccos(np.clip(cosang, -1.0, 1.0)) > limit:
                return False
        return True

    limit = half_fov * 0.92
    aim = 0.5 * stature
    for cut in walk.CUTS:
        framed = walk.frame_offset(cut.offset, stature, half_fov, aim)
        assert fits(framed, aim, limit), cut.name
        # never moves closer than the artistic offset
        assert np.linalg.norm(framed) >= np.linalg.norm(cut.offset) - 1e-9, cut.name
        # and the chest aim really did fail for the high cuts (the regression)
        chest = 0.37 * stature
        assert not fits(cut.offset, chest, limit) or cut.name == "three_quarter"


def test_a_tall_avatar_is_framed_from_further_away():
    """A taller body needs the same shot from further away or the head leaves the frame."""
    stature = 2.20
    half_fov = walk.half_vertical_fov(50.0, (1920, 1080))
    aim = 0.5 * stature
    for cut in walk.CUTS:
        framed = walk.frame_offset(cut.offset, stature, half_fov, aim)
        assert np.linalg.norm(framed) > np.linalg.norm(cut.offset), cut.name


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
        "walk_controls": {"seconds": 60, "every": 2, "cache": str(folder / "cache"),
                          "render_budget_s": 90},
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
            assert legacy["render_budget_s"] == 90  # the render's wall-clock budget travels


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


def test_rebudget_halves_samples_only_when_the_projection_overruns():
    """The render budget (3 minutes by default) adapts quality, never runs unbounded."""
    slow = [4.0, 2.0, 2.0, 2.0]    # warm-up frame, then steady 2 s frames
    fast = [1.0, 0.5, 0.5, 0.5]    # steady half-second frames
    assert walk.rebudget(8, slow, 4, 200, 10.0, 180) == 4    # would overrun → halved
    assert walk.rebudget(8, fast, 4, 200, 1.0, 180) == 8     # comfortably inside → unchanged
    assert walk.rebudget(2, slow, 4, 200, 100.0, 180) == 2   # the floor is respected
    assert walk.rebudget(8, slow, 197, 200, 10.0, 180) == 8  # too few frames left to matter
    assert walk.rebudget(8, [], 0, 200, 0.0, 180) == 8      # nothing measured yet
    assert walk.rebudget(8, slow, 4, 200, 10.0, 0) == 8      # no budget → never touches it


def test_walk_render_keeps_its_session_and_still_redraws(tmp_path):
    """The walk render holds one render session across the frame loop (the fix that
    took a 4 s/frame stall to 0.5 s on WSL). Each frame must still show the mesh as
    it is NOW — persistent data must never freeze the first render."""
    bpy = pytest.importorskip("bpy")
    from PIL import Image

    scene = bpy.context.scene
    was = (scene.render.engine, scene.render.use_persistent_data,
           scene.render.resolution_x, scene.render.resolution_y, scene.camera,
           scene.render.filepath)
    objs_before = set(bpy.data.objects)
    try:
        scene.render.engine = "CYCLES"
        scene.cycles.samples = 2
        scene.cycles.use_denoising = False
        scene.render.use_persistent_data = True
        scene.render.resolution_x = scene.render.resolution_y = 64
        cam = bpy.data.objects.new("t_cam", bpy.data.cameras.new("t_cam"))
        scene.collection.objects.link(cam)
        scene.camera = cam
        cam.location = (0, -6, 0)
        cam.rotation_euler = (1.5708, 0, 0)
        bpy.ops.mesh.primitive_cube_add(location=(-1.0, 0, 0))
        cube = bpy.context.object
        cube.scale = (1.0, 1.0, 1.0)
        scene.render.filepath = str(tmp_path / "a.png")
        bpy.ops.render.render(write_still=True)
        cube.location = (1.0, 0, 0)  # move it across the frame
        bpy.context.view_layer.update()
        scene.render.filepath = str(tmp_path / "b.png")
        bpy.ops.render.render(write_still=True)
        a = np.asarray(Image.open(tmp_path / "a.png").convert("L"), dtype=float)
        b = np.asarray(Image.open(tmp_path / "b.png").convert("L"), dtype=float)
        assert abs(a - b).mean() > 2  # the second frame shows the cube where it is now
    finally:
        (scene.render.engine, scene.render.use_persistent_data,
         scene.render.resolution_x, scene.render.resolution_y,
         scene.camera, scene.render.filepath) = was
        for o in list(bpy.data.objects):
            if o not in objs_before:
                bpy.data.objects.remove(o, do_unlink=True)


def test_walk_render_runs_end_to_end_on_a_tiny_cache(tmp_path):
    """The real walk renderer, exercised on a six-frame cache: frames land on disk,
    the progress callback fires per frame, the report carries engine/samples/budget,
    and no frame is blank."""
    from fitme.body.gait import Gait
    from fitme.body.sizes import mannequin

    cache = tmp_path / "cache"
    cache.mkdir()
    body = mannequin("young_adults", "male", "M")
    gait = Gait(body, "ramp_walk", 24)
    n = 12
    np.savez_compressed(cache / "faces.npz", cloth=np.array([[0, 1, 2, 3]], dtype=np.int32))
    verts = np.array([[[0.0, 0.0, 1.0], [0.3, 0.0, 1.0],
                       [0.3, 0.0, 1.3], [0.0, 0.0, 1.3]]] * n, dtype=np.float32)
    np.save(cache / "cloth_00.npy", verts)
    (cache / "walk.json").write_text(json.dumps(
        {"schema_version": "1.0", "first_time": 0.0, "gait_fps": 24,
         "gait_preset": "ramp_walk", "frames": n, "complete": True, "names": ["cloth"]}))

    events = []
    rep = walk.walk_render(body, gait, cache, tmp_path / "frames", pixels=(160, 90),
                           every=2, samples=2, engine="CYCLES", device="CPU",
                           progress=lambda f, t, c: events.append((f, t, c)),
                           budget_s=120)
    assert rep["frames"] == 6 and rep["fps"] == 12 and rep["engine"] == "CYCLES"
    assert rep["samples"] == 2 and rep["budget_s"] == 120.0
    assert len(list((tmp_path / "frames").glob("f_*.png"))) == 6
    assert [e[0] for e in events] == list(range(6))          # every frame reported
    assert rep["blank_frames"] == []


def test_worst_survives_an_unmeasured_cloth():
    """agent-dde956d36b: a bake that explodes during the ramp has measured nothing —
    worst() must return an unmeasured verdict, never crash the job on reports[0]."""
    from fitme.garment.check import unmeasured, worst

    empty = worst([])
    assert empty["exploded"] is False and empty["measured"] is False
    assert unmeasured(5)["vertices"] == 5
    r1 = {"exploded": False, "penetration_count": 3, "lowest_z": 0.1, "vertices": 10}
    r2 = {"exploded": True, "penetration_count": 7, "lowest_z": -0.2, "vertices": 10}
    w = worst([r1, r2])
    assert w["exploded"] is True and w["penetration_count"] == 7 and w["lowest_z"] == -0.2


def test_bake_reports_an_unmeasured_cloth_instead_of_crashing():
    """The same job, one layer deeper: the bake's per-cloth report must survive a
    sim that stopped before a single recorded frame was measured."""
    import fitme.blender.cloth as cloth

    class Tiny:  # just enough Cloth for the report
        rest = np.zeros((4, 3))

    exploded = cloth._measured([], Tiny(), broke=True)   # blew up in the ramp
    assert exploded["exploded"] is True and exploded["measured"] is False
    assert exploded["vertices"] == 4
    timed_out = cloth._measured([], Tiny(), broke=False)  # the clock ran out first
    assert timed_out["exploded"] is False and timed_out["measured"] is False
    measured = cloth._measured([{"exploded": False, "lowest_z": 0.0, "vertices": 4}],
                               Tiny(), broke=True)
    assert measured["exploded"] is False and "measured" not in measured  # measurements win


def test_cache_is_complete_refuses_unwritten_tails(tmp_path):
    """An incomplete bake leaves uninitialised frames — the render must refuse it,
    not put garbage cloth into a video."""
    (tmp_path / "walk.json").write_text(json.dumps({"complete": False}))
    assert not walk.cache_is_complete(tmp_path)
    (tmp_path / "walk.json").write_text(json.dumps({"complete": True}))
    assert walk.cache_is_complete(tmp_path)
    assert not walk.cache_is_complete(tmp_path / "missing")


def _garment_cache(cache: Path, y: float):
    """A one-piece garment cache in metres, exactly as the real bake writes them."""
    from fitme.body.gait import Gait
    from fitme.body.sizes import mannequin

    cache.mkdir(parents=True, exist_ok=True)
    body = mannequin("young_adults", "male", "M")
    gait = Gait(body, "ramp_walk", 24)
    n = 12
    np.savez_compressed(cache / "faces.npz", cloth=np.array([[0, 1, 2, 3]], dtype=np.int32))
    verts = np.array([[[0.0, y, 1.10], [0.30, y, 1.10], [0.30, y, 1.35], [0.0, y, 1.35]]] * n,
                     dtype=np.float32)
    np.save(cache / "cloth_00.npy", verts)
    (cache / "walk.json").write_text(json.dumps(
        {"schema_version": "1.0", "first_time": 0.0, "gait_fps": 24,
         "gait_preset": "ramp_walk", "frames": n, "complete": True, "names": ["cloth"]}))
    return body, gait, cache


def test_garment_is_visible_in_the_rendered_walk(tmp_path):
    """The walk video once came out with a naked avatar: the cache holds metres and
    the render divided by 1000. Two renders — garment in shot and parked out of it —
    must differ by a real patch of pixels."""
    from PIL import Image

    body, gait, cache = _garment_cache(tmp_path / "a" / "cache", -0.30)   # on the chest
    rep = walk.walk_render(body, gait, cache, tmp_path / "fa", pixels=(240, 135), every=2,
                           samples=4, engine="CYCLES", device="CPU", frame_spans=[(0, 1)])
    assert rep["device_actual"] == "CPU"     # truthful telemetry on a machine without a card
    body, gait, cache = _garment_cache(tmp_path / "b" / "cache", 8.0)     # out of the shot
    walk.walk_render(body, gait, cache, tmp_path / "fb", pixels=(240, 135), every=2,
                     samples=4, engine="CYCLES", device="CPU", frame_spans=[(0, 1)])
    a = np.asarray(Image.open(tmp_path / "fa" / "f_000000.png").convert("L"), dtype=float)
    b = np.asarray(Image.open(tmp_path / "fb" / "f_000000.png").convert("L"), dtype=float)
    assert int((np.abs(a - b) > 10).sum()) > 40      # the garment really is in the picture


def test_series_measures_the_garment_in_metres(tmp_path):
    """The framing check must see the garment at its real size — divided by 1000 it
    was a speck at the origin and the QC re-rendered whole cuts for nothing."""
    body, gait, cache = _garment_cache(tmp_path / "cache", -0.30)
    arr = np.load(cache / "cloth_00.npy")
    arr[:, :, 2] += 1.0     # now reaching z ≈ 2.35, above the mannequin's head
    np.save(cache / "cloth_00.npy", arr)
    out = walk.series(body, gait, cache, every=2)
    assert out and max(s["bbox_m"]["max"][2] for s in out) > 2.0


def test_enable_cycles_device_speaks_the_scenes_language():
    """scene.cycles.device accepts only 'GPU' or 'CPU' — 'CUDA' there raised a TypeError
    that was swallowed, and every walk silently rendered on the processor while the
    graphics card sat idle."""
    class Dev:
        def __init__(self, type_):
            self.type, self.use = type_, False

    class Prefs:
        compute_device_type = None

        def __init__(self):
            self.devices = [Dev("CPU"), Dev("CUDA")]

        def get_devices(self):
            pass

    from fitme.blender.render import enable_cycles_device

    fake = Prefs()
    assert enable_cycles_device("CUDA", prefs=fake) == "GPU"
    assert fake.compute_device_type == "CUDA"
    assert [d.use for d in fake.devices] == [False, True]   # only the card renders
    assert enable_cycles_device("OPTIX", prefs=fake) == "CPU"  # no OptiX card here
    assert enable_cycles_device("CPU", prefs=fake) == "CPU"


def test_stage_cuts_fall_back_to_the_standard_angles():
    """No stage, or a stage without cuts: the four standard camera angles."""
    assert walk.stage_cuts(None) is walk.CUTS
    assert walk.stage_cuts({"params": {}}) is walk.CUTS
    stage = {"params": {"cuts": [
        {"name": "front", "share": 1.0, "mode": "dolly", "offset": [4.0, 0.0, 1.2]}]}}
    cuts = walk.stage_cuts(stage)
    assert cuts[0].offset == (4.0, 0.0, 1.2) and len(cuts) == 1


def test_walk_render_reuses_a_cached_stage(tmp_path):
    """A job that carries a cached stage renders from it — the report says so and the
    camera moves to the stage's own position."""
    body, gait, cache = _garment_cache(tmp_path / "cache", 8.0)
    stage = {"stage_id": "white-studio", "name": "White studio ramp", "params": {
        "floor_colour": [0.9, 0.9, 0.9], "background": [0.95, 0.95, 0.95],
        "cuts": [{"name": "front", "share": 1.0, "mode": "dolly", "offset": [4.0, 0.0, 1.2]}]}}
    rep = walk.walk_render(body, gait, cache, tmp_path / "frames", pixels=(240, 135), every=2,
                           samples=4, engine="CYCLES", device="CPU", frame_spans=[(0, 1)],
                           stage=stage)
    assert rep["stage"]["stage_id"] == "white-studio" and rep["stage"]["reused"] is True
    assert [c["name"] for c in rep["cuts"]] == ["front"]      # the stage's own cuts


# ------------------------------------------------- the owner's three stage looks (24 Dec)

def _stage_scene(stage_params):
    import bpy

    scene, cam = walk._scene({"stage_id": "t", "params": stage_params})
    return scene, cam, {o.name: o for o in bpy.data.objects}


def test_the_white_cyclorama_stage_is_a_seamless_sweep_that_blocks_no_light():
    """The curved wall surrounds every camera angle but never blocks the lights or sky."""
    from fitme.rampwalk import BUILTIN_BY_ID

    scene, cam, objects = _stage_scene(BUILTIN_BY_ID["white_cyclorama"]["params"])
    wall = objects["cyclorama"]
    assert wall.visible_shadow is False and wall.visible_diffuse is False
    rough = objects["ramp"].data.materials[0].node_tree.nodes["Principled BSDF"] \
        .inputs["Roughness"].default_value
    assert abs(rough - 0.55) < 1e-6                        # matte-to-semi-gloss
    assert cam.data.lens == 50.0 and cam.data.dof.use_dof is False


def test_the_dark_industrial_stage_is_spots_rims_trusses_and_shallow_focus():
    from fitme.rampwalk import BUILTIN_BY_ID

    scene, cam, objects = _stage_scene(BUILTIN_BY_ID["dark_industrial"]["params"])
    names = set(objects)
    assert {"spot", "rim", "pillar 0", "truss 0"} <= names
    assert cam.data.lens == 85.0 and cam.data.dof.use_dof is True
    assert abs(cam.data.dof.aperture_fstop - 2.2) < 1e-6
    assert "haze" in names                                # the faint atmospheric depth
    floor_shader = objects["ramp"].data.materials[0].node_tree.nodes["Principled BSDF"]
    assert abs(floor_shader.inputs["Roughness"].default_value - 0.28) < 1e-6  # polished concrete


def test_the_outdoor_water_stage_has_a_raised_walkway_over_mirror_water():
    from fitme.rampwalk import BUILTIN_BY_ID

    scene, cam, objects = _stage_scene(BUILTIN_BY_ID["outdoor_water"]["params"])
    walkway = objects["ramp walkway"]
    water = objects["water"]
    assert walkway.location.z > water.location.z           # raised above the water
    water_shader = water.data.materials[0].node_tree.nodes["Principled BSDF"]
    assert water_shader.inputs["Roughness"].default_value < 0.1   # still, mirror-like
    assert "dusk sun" in objects and "column 0" in objects  # sky light and colonnade
    assert cam.data.lens == 35.0


def test_the_breeze_is_a_real_force_on_the_cloth():
    """The outdoor stage's breeze (owner: 'gentle open-air breeze adds mild, continuous
    directional flutter') — a force field the cloth solver feels. Measured: Blender's
    WIND field type never reaches the solver in this build, FORCE does."""
    import bpy

    from fitme.blender.common import reset
    from fitme.blender.cloth import add_breeze

    reset(24)
    breeze = add_breeze(0.5)
    assert breeze.field.type == "FORCE"
    assert breeze.field.strength > 0 and breeze.field.noise > 0


# ---------------------------------------------------------------- the walk wears the fitted garment

def _woman():
    """The 88/72/96 cm shopper the fit modes were first tried on."""
    from fitme.body.solve import from_measurements
    from fitme.garment.outfit import frame_for

    return frame_for(from_measurements("female", 30, {"stature": 1.62, "chest": 0.88,
                                                      "waist": 0.72, "hip": 0.96}))


def _shirt():
    from fitme.garment.catalogue import entries

    return next(e for e in entries() if e.id == "young-adults-female-formal-shirt")


def test_walk_cut_uses_the_fitted_frames_and_ease(tmp_path):
    """The walk must re-assemble the garment the fit made — its cut bodies, its ease.
    Before 24 Dec the walk cut the outfit tight on the bare body and the cloth tore."""
    from fitme.fitting import Mode, plan

    woman = _woman()
    shirt = _shirt()
    spec = shirt.spec
    ease = {"chest": 0.02, "waist": 0.02, "hip": 0.02, "thigh": 0.02, "arm": 0.02, "calf": 0.02}
    pl = plan(spec, woman, Mode.custom, "female", 30, shirt.category, shirt.id, "", ease)
    cut_files = []
    for i, p in enumerate(pl.pieces):
        f = tmp_path / f"cut_{i}.npz"
        p.cut_for.body.save(f)
        cut_files.append(str(f))
    frames, got_ease, extra, note = walk.walk_cut(
        spec, woman.body, woman,
        {"cut": cut_files, "ease": ease, "fit_mode": "custom_tailored"})
    assert note["source"] == "fit" and note["mode"] == "custom_tailored"
    assert len(frames) == len(spec.ordered())
    assert got_ease == ease and extra == 0.0


def test_walk_cut_rebuilds_the_careful_sizing_when_the_fit_is_missing(tmp_path):
    """No cut in the job (older jobs, hand-written ones) → the same careful sizing the
    fit uses: cut for a size mannequin with real room, never tight on the bare body."""
    woman = _woman()
    spec = _shirt().spec
    frames, ease, extra, note = walk.walk_cut(spec, woman.body, woman, {})
    assert note["source"] == "rebuilt"
    assert len(frames) == len(spec.ordered())
    # auto mode cuts the shirt for a standard size — smaller than the wearer's own girth
    # where the tier is smaller, but with the chart's ease; the frame is a mannequin,
    # not the bare body the old code cut tight on
    assert frames[0] is not woman
    assert frames[0].girth["chest"] <= woman.girth["chest"] + 0.5
    # and a hand-written mode still resolves safely
    _, _, _, note2 = walk.walk_cut(spec, woman.body, woman, {"fit_mode": "auto"})
    assert note2["mode"] == "auto_size_tier"


def test_extra_ease_adds_room_to_every_part():
    """The tear repair: extra room per part, on top of whatever base ease applies."""
    from fitme.garment.build import Sizer
    from fitme.garment.spec import Fit

    woman = _woman()
    plain, roomy = Sizer(woman), Sizer(woman, None, 0.02)
    for part in ("chest", "waist", "hip"):
        assert roomy.ease(Fit.regular, part) == pytest.approx(
            plain.ease(Fit.regular, part) + 0.02)
    # an explicit override ease gets the room too
    ov = Sizer(woman, {"chest": 0.03}, 0.01)
    assert ov.ease(Fit.regular, "chest") == pytest.approx(0.04)


def test_torn_pieces_reads_overstretch_as_tears():
    """Sustained over-stretch reads as torn cloth; healthy and unmeasured rows do not.
    Calibrated on real bakes (24 Dec): healthy walks measure p95 1.29-1.41 and single
    pin-edge stretch ratios of 3-8 are normal — only the sustained measures count."""
    from fitme.garment.check import torn_pieces

    rows = [{"piece": "00 shirt", "stretch_median": 1.2, "stretch_p95": 1.7},
            {"piece": "01 jeans", "stretch_median": 1.01, "stretch_p95": 1.38},
            {"piece": "02 scarf", "stretch_p95": 99.0, "measured": False}]
    assert torn_pieces(rows) == ["00 shirt"]
    # a healthy garment with a scary single-edge max is NOT torn
    assert torn_pieces([{"piece": "ok", "stretch_median": 1.02, "stretch_p95": 1.39,
                         "stretch_max": 7.4}]) == []
    # the whole garment under tension is torn even when p95 alone passes
    assert torn_pieces([{"piece": "tight", "stretch_median": 1.16, "stretch_p95": 1.4}]) \
        == ["tight"]
    assert torn_pieces([]) == []


def test_save_looks_round_trip_keeps_the_garments_colours(tmp_path):
    """The bake saves every piece's look with the cache, so the walk video can wear
    the garment's real colours and patterns."""
    from fitme.garment.outfit import assemble

    woman = _woman()
    shirt = _shirt()
    spec = shirt.spec
    built = assemble(spec, woman, woman)
    walk.save_looks(tmp_path, built, spec, woman.body)
    looks = walk.load_looks(tmp_path)
    assert looks is not None and len(looks) == len(built.cloths)
    first = looks[0]
    piece = spec.ordered()[built.piece_of[0]]
    assert first["look"]["colour"] == piece.look.colour
    assert first["fabric"] == piece.fabric.value
    assert first["panels"] and first["flat"].ndim == 3 and first["flat"].shape[1:] == (4, 2)
    assert first["panel"].ndim == 1 and len(first["panel"]) == len(first["flat"])


def test_looks_from_spec_gives_old_caches_their_base_colour():
    """Caches baked before colours: a matching spec still colours the garment (base
    colour and fabric, no pattern); a mismatch means grey, never mis-coloured pieces."""
    spec = {"name": "red shirt", "pieces": [
        {"kind": "top", "name": "shirt", "look": {"colour": "#cc2222"}}]}
    looks = walk.looks_from_spec(spec, 1, 1.7)
    assert looks and looks[0]["look"]["colour"] == "#cc2222" and looks[0]["panels"] is None
    assert walk.looks_from_spec(spec, 2, 1.7) is None
    assert walk.looks_from_spec(None, 1, 1.7) is None


def test_the_garment_material_wears_its_colour_and_pattern(tmp_path):
    """Real Blender material: base colour (linear), fabric roughness — and with flat
    coordinates, a painted pattern sheet carrying both stripe colours."""
    bpy = pytest.importorskip("bpy")
    from PIL import Image

    from fitme.blender.common import new_mesh

    bpy.ops.wm.read_factory_settings(use_empty=True)
    o = new_mesh("shirt", np.array([[0, 0, 0], [0.2, 0, 0], [0.2, 0.2, 0], [0, 0.2, 0]], float),
                 np.array([[0, 1, 2, 3]]))
    look_doc = {"look": {"colour": "#cc2222", "pattern": "solid"}, "fabric": "cotton",
                "across": False, "k": 1.0, "panels": None}
    walk._garment_material(o, look_doc, tmp_path)
    shader = o.data.materials[0].node_tree.nodes["Principled BSDF"]
    base = shader.inputs["Base Color"].default_value
    assert base[0] > 0.5 and base[1] < 0.1 and base[2] < 0.1  # red, in linear light
    assert shader.inputs["Roughness"].default_value == pytest.approx(0.85)  # cotton

    o2 = new_mesh("striped", np.array([[0, 0, 0], [0.2, 0, 0], [0.2, 0.2, 0], [0, 0.2, 0]], float),
                  np.array([[0, 1, 2, 3]]))
    flat = np.array([[[0.0, 0.0], [0.2, 0.0], [0.2, 0.2], [0.0, 0.2]]])
    stripes = {"look": {"colour": "#102080", "pattern": "stripe", "pattern_colour": "#f0f0f0"},
               "fabric": "silk", "across": False, "k": 1.0, "panels": ["front"],
               "flat": flat, "panel": np.array([0])}
    walk._garment_material(o2, stripes, tmp_path)
    nodes = o2.data.materials[0].node_tree.nodes
    assert any(n.type == "TEX_IMAGE" for n in nodes)  # the painted sheet is wired in
    assert o2.data.uv_layers.get("UVMap") and o2.data.uv_layers.get("weave")
    sheet = np.asarray(Image.open(tmp_path / "striped.png").convert("RGB"), dtype=float)
    dark = ((sheet[..., 2] > 90) & (sheet[..., 0] < 80)).mean()   # navy ground
    pale = (sheet.mean(2) > 170).mean()                          # the stripes
    assert dark > 0.3 and pale > 0.05  # both colours really painted
