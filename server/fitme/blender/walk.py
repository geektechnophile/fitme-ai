"""Output 3: the ramp walk.

One cloth simulation is baked to disk once (Slot 5); the camera cuts (Slot 6) all play that
same cache, so the folds and motion are identical from every angle; the frames are stitched
into the Output 3 video with FFmpeg (Slot 7). Optional frame interpolation (RIFE and friends)
is left to the caller — the walk renders at 12-24 fps and any interpolator can raise it.

Camera cuts follow the plan: front, 45-degree three-quarter, side profile, then the rear
walk-away. The first three travel alongside the walker; the last one is static so she recedes
into the ramp.

Run under a Blender Python (or the pip `bpy`): `import fitme.blender.walk`.
"""

from __future__ import annotations

import json
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from fitme.body.gait import Gait
from fitme.body.model import Body
from fitme.body import pose as posemod

SCENE_FPS = 240  # physics frames per second, cloth.py
VIDEO_DEFAULT = 12  # fps to render when frames are sampled every other cache frame
RENDER_BUDGET_S = 180.0  # a whole walk render should fit three minutes (local deploy)
MIN_SAMPLES = 2  # the adaptive render budget never goes below this
BUDGET_CHECKS = (4, 8, 16)  # rendered frames at which the render may re-budget itself


@dataclass(frozen=True)
class Cut:
    """One camera setup on the ramp. Offsets are metres from the walker's root, in the
    studio frame she walks along +X: positive x is ahead of her, negative y is her right."""

    name: str
    share: float  # fraction of the video
    mode: str  # "dolly" travels with her; "static" stays where the cut starts
    offset: tuple[float, float, float]


CUTS: tuple[Cut, ...] = (
    Cut("front", 0.25, "dolly", (5.5, 0.0, 1.25)),
    Cut("three_quarter", 0.25, "dolly", (4.2, -4.2, 1.35)),
    Cut("side_profile", 0.25, "dolly", (0.4, -5.2, 1.20)),
    Cut("rear_walk_away", 0.25, "static", (-5.0, 1.5, 1.35)),
)


@dataclass(frozen=True)
class Segment:
    cut: Cut
    first: int  # video frame, inclusive
    last: int  # video frame, exclusive


def cut_plan(frames: int, cuts: tuple[Cut, ...] = CUTS) -> list[Segment]:
    """Partition video frames over the cuts in order, by share."""
    if frames < len(cuts):
        raise ValueError(f"{frames} frames cannot hold {len(cuts)} cuts")
    out, first = [], 0
    for i, cut in enumerate(cuts):
        last = frames if i == len(cuts) - 1 else first + round(cut.share * frames)
        out.append(Segment(cut, first, min(last, frames)))
        first = min(last, frames)
    return out


def save_meta(cache_dir, cloths, gait: Gait, bake_report: dict) -> Path:
    """Cache folders carry their topology and timing: the render rebuilds everything from
    cache + this file alone."""
    import json

    folder = Path(cache_dir)
    folder.mkdir(parents=True, exist_ok=True)
    np.savez_compressed(folder / "faces.npz", **{c.name: c.faces for c in cloths})
    path = folder / "walk.json"
    path.write_text(json.dumps({
        "schema_version": "1.0",
        "first_time": bake_report["first_time"],
        "gait_fps": gait.fps,
        "gait_preset": str(getattr(gait, "preset", "ramp_walk")),
        "frames": bake_report["frames"],
        "complete": bool(bake_report["complete"]),
        "names": [c.name for c in cloths],
    }, indent=1))
    return path


def load_faces(cache_dir) -> dict[str, np.ndarray]:
    data = np.load(Path(cache_dir) / "faces.npz")
    return {name: data[name] for name in data.files}


def load_meta(cache_dir) -> dict:
    import json

    return json.loads((Path(cache_dir) / "walk.json").read_text())


def cache_is_complete(cache_dir) -> bool:
    """False when the bake that wrote this cache never finished — the unwritten tail
    holds uninitialised memory and must never be rendered into a video."""
    try:
        return bool(load_meta(cache_dir).get("complete", True))
    except Exception:
        return False


def cache_frame(video_frame: int, every: int, fps: int) -> int:
    """Video frame to cache frame; the cache runs at gait fps (24)."""
    return video_frame * every


def _flat(o, colour: tuple[float, float, float], roughness: float = 0.85):
    import bpy

    m = bpy.data.materials.new(o.name)
    m.use_nodes = True
    shader = m.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*colour, 1)
    shader.inputs["Roughness"].default_value = roughness
    o.data.materials.append(m)


def _scene(stage: dict | None = None):
    """A long grey ramp with sun lighting — directional light works at any distance.

    `stage` is a cached ramp-walk stage (fitme.rampwalk): its floor, background, lens
    and camera cuts replace the defaults, so a job reuses a built stage instead of
    generating one."""
    import bpy

    from fitme.blender import studio
    from fitme.blender.common import reset

    p = (stage or {}).get("params") or {}
    scene = reset(24)
    bpy.ops.mesh.primitive_plane_add(size=1, location=(40, 0, 0))
    floor = bpy.context.object
    floor.name = "ramp"
    floor.scale = (float(p.get("floor_length", 120.0)), float(p.get("floor_width", 12.0)), 1)
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _flat(floor, tuple(p.get("floor_colour", (0.42, 0.43, 0.45))), 0.9)
    studio.three_point()
    world = bpy.data.worlds.new("studio")
    world.use_nodes = True
    bg = tuple(p.get("background", (0.42, 0.43, 0.45)))
    world.node_tree.nodes["Background"].inputs[0].default_value = (*bg, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = float(
        p.get("background_strength", 0.6))
    scene.world = world
    scene.render.film_transparent = False
    cam_data = bpy.data.cameras.new("camera")
    cam_data.lens = float(p.get("lens_mm", 50.0))
    cam = bpy.data.objects.new("camera", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    return scene, cam


def stage_cuts(stage: dict | None) -> tuple[Cut, ...]:
    """The camera cuts of a cached stage, as Cut objects — the four standard angles."""
    params = (stage or {}).get("params") or {}
    raw = params.get("cuts")
    if not raw:
        return CUTS
    return tuple(Cut(name=str(c["name"]), share=float(c["share"]), mode=str(c["mode"]),
                     offset=tuple(float(v) for v in c["offset"])) for c in raw)


def rebudget(samples: int, times: list[float], done: int, total: int,
             elapsed: float, budget: float) -> int:
    """The sample count for the rest of a render that must fit its wall-clock budget.

    `times` are per-frame seconds so far (the first frame pays the one-off warm-up, so
    it is dropped once there is something better). When the projection would overrun,
    the count halves — never below MIN_SAMPLES and never when too few frames remain for
    the change to matter."""
    if not budget or samples <= MIN_SAMPLES or total - done <= 4 or not times:
        return samples
    steady = times[-3:] if len(times) >= 4 else times[-2:]
    per = sorted(steady)[len(steady) // 2]
    if elapsed + per * (total - done) <= budget:
        return samples
    return max(MIN_SAMPLES, samples // 2)


def _set_render_samples(scene, n: int) -> None:
    if scene.render.engine == "CYCLES":
        scene.cycles.samples = n
    else:
        try:
            scene.eevee.taa_render_samples = n
        except Exception:
            pass


def walk_render(body: Body, gait: Gait, cache_dir, out_dir, *,
                pixels: tuple[int, int] = (1920, 1080), every: int = 2,
                cuts: tuple[Cut, ...] = CUTS, samples: int = 8,
                engine: str | None = None, device: str = "CPU", progress=None,
                frame_spans: list[tuple[int, int]] | None = None,
                distance_scale: float = 1.0, exposure_ev: float = 0.0,
                budget_s: float = 0.0, stage: dict | None = None) -> dict:
    """Render the cached walk as sequential camera cuts. Returns the telemetry report.

    `frame_spans` (video-frame ranges) re-render only those frames — the self-healing
    repair path; `distance_scale` moves the camera in or out and `exposure_ev` shifts the
    exposure for the re-rendered frames. Frame file names are stable across passes, so the
    affected cut is simply overwritten and the stitcher picks up the whole sequence.
    """
    import bpy
    from mathutils import Vector

    from fitme.blender.common import new_mesh

    t0 = time.time()
    folder = Path(cache_dir)
    faces = load_faces(folder)
    arrays = {name: np.load(folder / f"cloth_{i:02d}.npy", mmap_mode="r")
              for i, name in enumerate(faces)}
    if not arrays:
        raise ValueError(f"no cloth caches in {folder}")
    cached = min(a.shape[0] for a in arrays.values())
    frames = cached // every  # video frames
    if frames < 1:
        raise ValueError("cache is shorter than one video frame")
    fps = gait.fps // every
    if cuts is CUTS and stage:
        cuts = stage_cuts(stage)
    plan = cut_plan(frames, cuts)

    scene, cam = _scene(stage)
    scene.render.resolution_x, scene.render.resolution_y = pixels
    scene.render.engine = engine or "CYCLES"
    # Keep the render session (and its loaded kernels + denoiser) alive across the
    # frame loop: restarting it per frame cost ~3.5 s of every frame on WSL.
    scene.render.use_persistent_data = True
    scene.render.image_settings.compression = 0  # frames are transient — save time, not disk
    scene.render.image_settings.color_mode = "RGB"  # the video has no alpha channel
    if scene.render.engine == "CYCLES":
        scene.cycles.samples = samples
        scene.cycles.use_denoising = True
        try:
            from fitme.blender.render import enable_cycles_device
            device_actual = enable_cycles_device(
                device if device in ("CPU", "OPTIX", "CUDA") else "CPU")
        except Exception:
            device_actual = "CPU"
        scene.cycles.device = device_actual
        if device_actual == "GPU":
            # The denoiser must run on the card too: re-initialising it on the
            # processor every frame cost ~4 s of every frame on WSL (measured).
            try:
                scene.cycles.denoising_use_gpu = True
            except Exception:
                pass
    else:                       # EEVEE: keep the sample budget the job asked for
        device_actual = "GPU" if device == "GPU" else device
        try:
            scene.eevee.taa_render_samples = samples
        except Exception:
            pass
    if exposure_ev:
        scene.view_settings.exposure = exposure_ev
    budget = float(budget_s) if budget_s else RENDER_BUDGET_S

    body_o = new_mesh("body", body.vertices.copy(), body.faces)
    _flat(body_o, (0.55, 0.42, 0.34), 0.75)  # skin-toned matte
    cloth_os = []
    for name, f in faces.items():
        # The cache holds garment positions in metres, exactly as the bake measured
        # them — dividing by 1000 here once shrank every garment to 1/1000 size and
        # the walk video came out with a naked avatar.
        o = new_mesh(name, np.asarray(arrays[name][0]), f)
        _flat(o, (0.85, 0.85, 0.88), 0.6)  # the garment reads light grey in motion
        cloth_os.append((o, arrays[name]))

    meta = load_meta(folder)
    first_time = float(meta.get("first_time", 0.0))
    gait.clip = (first_time, first_time + (cached - 1) / gait.fps)  # the ending plays here
    height = 0.37 * body.stature  # chest height to aim at
    # The cameras frame the avatar, not a fixed height: a tall body needs the same
    # shot from further away, otherwise the head or feet land outside the frame and
    # the whole render runs a second time to fix it.
    stature_scale = float(np.clip(body.stature / 1.72, 0.55, 1.6))

    def root_at(step: int) -> Vector:
        return Vector(gait.pose(first_time + step / gait.fps)[1])

    written = []
    wanted = (None if frame_spans is None
              else [(int(a), int(b)) for a, b in frame_spans])
    samples_used = samples
    frame_times: list[float] = []
    t_render0 = time.time()
    for seg in plan:
        static_at = root_at(cache_frame(seg.first, every, gait.fps)) if seg.cut.mode == "static" else None
        for f in range(seg.first, seg.last):
            if wanted is not None and not any(a <= f < b for a, b in wanted):
                continue  # this pass repairs other frames
            step = cache_frame(f, every, gait.fps)
            t = first_time + step / gait.fps
            pose, root = gait.pose(t)
            q, p = posemod.transforms(body, pose, root)
            verts = posemod.skin(body, q, p)
            body_o.data.vertices.foreach_set("co", verts.ravel())
            body_o.data.update()
            for o, arr in cloth_os:
                o.data.vertices.foreach_set("co", np.asarray(arr[step]).ravel())
                o.data.update()
            bpy.context.view_layer.update()  # deformed meshes must reach the session
            base = static_at if static_at is not None else root
            cam.location = (Vector(base)
                           + Vector(seg.cut.offset) * float(distance_scale) * stature_scale)
            target = Vector(root) + Vector((0, 0, height))
            cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
            out = Path(out_dir)
            out.mkdir(parents=True, exist_ok=True)
            scene.render.filepath = str(out / f"f_{f:06d}.png")
            t_frame = time.time()
            bpy.ops.render.render(write_still=True)
            frame_times.append(time.time() - t_frame)
            written.append(Path(scene.render.filepath))
            # Keep the whole render inside its budget: measure the real machine, and
            # if the projection would overrun, halve the samples (with a note on the
            # job card) instead of silently running for minutes.
            if budget and wanted is None and len(frame_times) in BUDGET_CHECKS:
                new = rebudget(samples_used, frame_times, len(frame_times), frames,
                               time.time() - t_render0, budget)
                if new != samples_used:
                    print("EVENT " + json.dumps({
                        "status": "PROGRESS", "stage": "walk_render",
                        "detail": f"render budget: samples lowered to {new} "
                                  f"(was {samples_used}) to stay inside the "
                                  f"{budget / 60:.0f}-minute budget"}), flush=True)
                    samples_used = new
                    _set_render_samples(scene, new)
            if progress:
                progress(f, frames, seg.cut.name)
    return {
        "schema_version": "1.0",
        "cache": str(folder),
        "cache_frames": int(cached),
        "frames": frames,
        "fps": fps,
        "seconds": round(frames / fps, 3),
        "resolution": list(pixels),
        "engine": scene.render.engine,
        "device_actual": device_actual if scene.render.engine == "CYCLES" else None,
        "samples": samples_used if scene.render.engine == "CYCLES" else None,
        **({"samples_requested": samples} if samples_used != samples else {}),
        "budget_s": budget,
        "cuts": [{"name": s.cut.name, "first": s.first, "last": s.last - 1,
                  "mode": s.cut.mode} for s in plan],
        "repair": {"frame_spans": wanted, "distance_scale": distance_scale,
                   "exposure_ev": exposure_ev} if wanted is not None or
                 distance_scale != 1.0 or exposure_ev else None,
        "stage": {"stage_id": (stage or {}).get("stage_id", "default"),
                  "name": (stage or {}).get("name", "Default ramp stage"),
                  "reused": bool(stage)} if stage is not None else None,
        "blank_frames": blank_check(sorted(Path(out_dir).glob("f_*.png"))),
        "seconds_taken": round(time.time() - t0, 1),
    }


def blank_check(frames, threshold: float = 1.5) -> list[str]:
    """Frames that are blank or corrupted: near-uniform or black."""
    from PIL import Image

    bad = []
    for path in frames:
        try:
            a = np.asarray(Image.open(path).convert("L"), dtype=float)
        except Exception:
            bad.append(str(path))
            continue
        if float(a.std()) < threshold or float(a.mean()) < 3.0:
            bad.append(str(path))
    return bad


def stitch(out_dir, fps: int, out, pattern: str = "f_%06d.png") -> Path:
    """Slot 7: stitch the cut frames into the Output 3 video with FFmpeg."""
    import imageio_ffmpeg

    exe = imageio_ffmpeg.get_ffmpeg_exe()
    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)
    r = subprocess.run([exe, "-y", "-framerate", str(fps), "-start_number", "0",
                        "-i", str(Path(out_dir) / pattern), "-pix_fmt", "yuv420p",
                        "-c:v", "libx264", "-crf", "18", str(out)],
                       capture_output=True, text=True)
    if r.returncode or not out.exists() or out.stat().st_size < 1024:
        raise RuntimeError(f"ffmpeg failed: {r.stderr[-400:]}")
    return out


def series(body: Body, gait: Gait, cache_dir, every: int, cuts: tuple[Cut, ...] = CUTS) -> list[dict]:
    """One telemetry sample per camera cut: bounding box of body + cloth at the cut's
    first frame, in metres."""
    folder = Path(cache_dir)
    meta = load_meta(folder)
    first_time = float(meta.get("first_time", 0.0))
    arrays = [np.load(folder / f"cloth_{i:02d}.npy", mmap_mode="r")
              for i in range(len(load_faces(folder)))]
    cached = min(a.shape[0] for a in arrays)
    gait.clip = (first_time, first_time + (cached - 1) / gait.fps)  # the ending plays here
    out = []
    for seg in cut_plan(cached // every, cuts):
        if seg.last <= seg.first:
            continue  # a walk too short to reach this camera angle
        step = cache_frame(seg.first, every, gait.fps)
        t = first_time + step / gait.fps
        pose, root = gait.pose(t)
        q, p = posemod.transforms(body, pose, root)
        pts = [posemod.skin(body, q, p)] + [np.asarray(a[step]) for a in arrays]
        all_pts = np.concatenate(pts)
        out.append({"time_s": round(t, 2), "cut": seg.cut.name,
                    "bbox_m": {"min": all_pts.min(0).tolist(), "max": all_pts.max(0).tolist()}})
    return out


def main(job_file: str) -> int:
    """Job-service entry: `phase` "bake" simulates the walk to a cache; "render" cuts the
    cache into Output 3. Writes the legacy report the worker reads."""
    import json

    from fitme.body.model import Body
    from fitme.body.gait import Gait
    from fitme.blender.cloth import bake, fit as cloth_fit
    from fitme.garment.outfit import assemble, frame_for
    from fitme.garment.spec import GarmentSpec

    job = json.loads(Path(job_file).read_text())
    folder = Path(job["folder"])
    folder.mkdir(parents=True, exist_ok=True)
    report_path = Path(job.get("report") or folder / "check.json")
    body = Body.load(job["body"])
    # The walk itself is reusable: a built walk type arrives as a cached style and is
    # replayed instead of being generated again; without one the body's own sex and age
    # pick the walk.
    from fitme.body.gait import Style

    cached_style = job.get("walk_style")
    gait = Gait(body, job.get("walk_type") or "auto", 24,
                style=Style(**cached_style) if isinstance(cached_style, dict) else None)
    # the cloth kinematics of the walk's category (owner's 24 Dec spec): the profile
    # scales the fabric's own dynamics during the bake
    from fitme.rampwalk import cloth_profile as cloth_profile_for

    profile = job.get("cloth_profile")
    if profile is None:
        shape = getattr(body, "shape", None)
        profile = cloth_profile_for(job.get("walk_type"),
                                    str(getattr(shape, "sex", "female")),
                                    float(getattr(shape, "age", 30.0)))
    if isinstance(cached_style, dict):
        print("EVENT " + json.dumps({
            "status": "PROGRESS", "stage": job.get("phase", "walk_render"),
            "detail": f"reusing the cached ramp walk '{job.get('walk_type')}' "
                      "instead of generating it"}), flush=True)
    cache = Path(job.get("cache") or folder / "cache")
    faults: list[str] = []
    check: dict = {"faults": faults, "blender": None,
                   "walk_type": {"type_id": getattr(gait, "preset", "auto"),
                                 "reused": isinstance(cached_style, dict)}}

    if job.get("phase", "render") == "bake":
        spec = GarmentSpec.model_validate(job["spec"])
        worn = frame_for(body)
        frames = [frame_for(Body.load(p)) for p in (job.get("cut") or [])] or worn
        built = assemble(spec, frames, worn)
        cloths, fabrics = built.cloths, built.fabrics
        seconds = float(job.get("seconds") or 60)
        # One wall-clock budget covers every try AND the agent's retries of this
        # stage (past time counts against it): the job must end predictably.
        budget = float(job.get("time_budget_s") or
                       (360 if seconds <= 15 else 540 if seconds <= 30 else 1200))
        prior = 0.0
        if report_path.exists():
            try:
                prior = float(json.loads(report_path.read_text())
                              .get("baked", {}).get("stage_seconds", 0))
            except Exception:
                prior = 0.0
        t_stage = time.time()
        deadline = time.time() + max(20.0, budget - prior)
        # A short preview simulates at Blender's default quality (5) — about half the
        # cost of the full-length setting; the retry ladder raises it if it explodes.
        sim = {"cloth_substeps": job.get("cloth_substeps", 5 if seconds <= 30 else 10),
               "collision_margin": job.get("collision_margin", 0.003),
               "collision_quality": job.get("collision_quality", 2),
               "air": job.get("air", 2.0),
               "ramp_scale": job.get("ramp_scale", 1.0),
               "max_retries": job.get("max_retries", 2),
               "profile": profile or {}}
        print("EVENT " + json.dumps({
            "status": "PROGRESS", "stage": "walk_bake",
            "detail": f"simulating {seconds:.0f} s of walk at quality {sim['cloth_substeps']} "
                      f"({(budget - prior) / 60:.0f}-minute budget)"}),
            flush=True)
        settle = cloth_fit(body, cloths, fabrics, sim)
        exploded = [r["piece"] for r in settle["report"] if r["exploded"]]
        if exploded:
            faults.append("the cloth exploded: " + ", ".join(exploded))
        else:
            # the walk sim is marginal: a bake that blows up mid-walk is re-baked
            # harder (the same bumps the QC policy prescribes) before giving up
            attempts = []
            for try_no in range(3):
                report = bake(body, cloths, fabrics, settle["settled"], gait, sim,
                              float(job.get("seconds", 60)) + 2.6, cache,
                              deadline=deadline)
                blew = [r["piece"] for r in report["report"] if r.get("exploded")]
                attempts.append({"try": try_no + 1, "sim": dict(sim),
                                 "complete": bool(report["complete"]),
                                 "stopped_at": report.get("stopped_at", 0),
                                 "timed_out": bool(report.get("timed_out")),
                                 "exploded": blew, "seconds": report["seconds"]})
                if report["complete"] or report.get("timed_out"):
                    break
                # Cheapest stabilisers first (they cost no run time): a bigger
                # collision gap and thicker air, then a gentler ramp and better
                # collision solves, and only last more quality steps.
                sim = {"cloth_substeps": min(40, round(sim["cloth_substeps"] * 1.25)),
                       "collision_margin": min(0.02, round(sim["collision_margin"] * 1.5, 5)),
                       "collision_quality": min(8, int(sim.get("collision_quality", 2)) + 2),
                       "air": min(6.0, round(float(sim.get("air", 2.0)) + 1.5, 1)),
                       "ramp_scale": min(2.5, round(float(sim.get("ramp_scale", 1.0)) * 1.4, 2)),
                       "max_retries": sim.get("max_retries", 2)}
            save_meta(cache, cloths, gait, report)
            stage_seconds = round(prior + (time.time() - t_stage), 1)
            check["baked"] = {"frames": report["frames"], "complete": bool(report["complete"]),
                              "seconds": report["seconds"], "cache": str(cache),
                              "stage_seconds": stage_seconds,
                              "timed_out": bool(report.get("timed_out")),
                              "attempts": attempts}
            if not report["complete"]:
                last = attempts[-1]
                if last.get("timed_out"):
                    faults.append(
                        f"the walk bake ran out of its {budget / 60:.0f}-minute budget "
                        f"(stopped at frame {last['stopped_at']} of {report['frames']}"
                        f"; {stage_seconds:.0f} s spent across retries)")
                else:
                    faults.append(
                        "the walk bake did not complete every frame (stopped at frame "
                        f"{last['stopped_at']} of {report['frames']}"
                        + (": the cloth exploded — " + ", ".join(last["exploded"])
                           if last["exploded"] else "")
                        + ")")
    else:
        every = int(job.get("every", 2))
        frames_dir = folder / "frames"
        repair = job.get("render_repair") or {}
        # The ramp stage is reusable too: the job carries the cached stage (id + params
        # + camera cuts) and the render builds from it instead of generating one.
        stage = job.get("stage")
        if isinstance(stage, dict) and stage.get("stage_id"):
            print("EVENT " + json.dumps({
                "status": "PROGRESS", "stage": "walk_render",
                "detail": f"using the cached ramp stage '{stage.get('name', stage['stage_id'])}' "
                          "instead of building one"}), flush=True)
        if not cache_is_complete(cache):
            # The bake stopped early and left unwritten frames: rendering them would
            # put garbage cloth into the video. Refuse with the story instead.
            faults.append("the walk bake did not finish, so the video was not rendered")
            check["render_skipped"] = "the walk cache is incomplete"
        else:
            from fitme.blender.render import resolve
            engine_name, device, notes = resolve(job.get("engine", "auto"))
            note_at = [0.0]

            def progress(f: int, total: int, cut: str) -> None:
                # Frame counts on the job card: first frame, last frame, and about one
                # every 2.5 seconds in between — visible progress without event spam.
                now = time.time()
                if f == 0 or f >= total - 1 or now - note_at[0] >= 2.5:
                    note_at[0] = now
                    print("EVENT " + json.dumps({
                        "status": "PROGRESS", "stage": "walk_render",
                        "detail": f"rendering frame {f + 1} of {total} ({cut})"}), flush=True)

            rep = walk_render(body, gait, cache, frames_dir,
                              pixels=(int(job.get("width", 1920)), int(job.get("height", 1080))),
                              every=every, samples=int(job.get("samples", 8)),
                              engine=engine_name, device=device, progress=progress,
                              frame_spans=[tuple(s) for s in repair["frame_spans"]]
                              if repair.get("frame_spans") else None,
                              distance_scale=float(repair.get("distance_scale", 1.0)),
                              exposure_ev=float(repair.get("exposure_ev", 0.0)),
                              budget_s=float(job.get("render_budget_s") or 0.0),
                              stage=stage if isinstance(stage, dict) else None)
            video = stitch(frames_dir, rep["fps"], Path(job.get("video") or folder / "output3.mp4"))
            rep["video"] = str(video)
            rep["series"] = series(body, gait, cache, every,
                                   cuts=stage_cuts(stage) if isinstance(stage, dict) else CUTS)
            rep["engine"] = engine_name
            rep["device"] = device
            rep["engine_notes"] = notes
            check |= rep
            if rep["blank_frames"]:
                faults.append(f"{len(rep['blank_frames'])} blank frames")
    report_path.write_text(json.dumps(check, indent=1))
    return 3 if faults else 0


if __name__ == "__main__":
    import sys

    sys.exit(main(sys.argv[1]))
