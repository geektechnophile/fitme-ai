"""Stage 5: Cycles render, fabric shading, tension map and the walk video.

All of it is driven by ``sim/fabric.json`` (sheen/fuzz/roughness/alpha per
material) and ``spec.json`` (size, category) so the look is reproducible from the
two contract files. Stills go to ``renders/``, the video to ``walk.mp4``.
"""

from __future__ import annotations

import math
import os
import shutil
import subprocess
from pathlib import Path

from pipeline.blender.common import Report, bpy, job_path, load_json, set_input

__all__ = ["render_stills", "render_tension_map", "render_walk_video", "setup_render"]


def setup_render(workspace: str | Path, report: Report, samples: int = 512, device: str = "GPU") -> dict:
    """Cycles + denoiser + film settings, and a studio light rig."""
    module = bpy()
    scene = module.context.scene
    scene.render.engine = "CYCLES"
    cycles = scene.cycles
    cycles.samples = samples
    cycles.use_denoising = True
    for denoiser in ("OPENIMAGEDENOISE", "OPTIX"):
        try:
            cycles.denoiser = denoiser
            break
        except TypeError:
            continue
    try:
        if device.upper() == "GPU":
            preferences = module.context.preferences.addons["cycles"].preferences
            for backend in ("OPTIX", "CUDA", "HIP", "METAL", "ONEAPI"):
                try:
                    preferences.compute_device_type = backend
                    preferences.get_devices()
                    if any(d.type == "GPU" for d in preferences.devices):
                        for d in preferences.devices:
                            d.use = True
                        scene.cycles.device = "GPU"
                        report.info(f"cycles: GPU ({backend})")
                        break
                except (TypeError, KeyError):
                    continue
            else:
                scene.cycles.device = "CPU"
                report.warn("no CUDA/OptiX/HIP device found; rendering on CPU")
    except (KeyError, AttributeError):  # pragma: no cover - headless builds
        scene.cycles.device = "CPU"

    scene.render.resolution_x = 1200
    scene.render.resolution_y = 1600
    scene.render.film_transparent = False
    scene.view_settings.view_transform = "AgX" if hasattr(scene.view_settings, "view_transform") else "Standard"
    scene.render.image_settings.file_format = "PNG"
    scene.render.filepath = str(Path(workspace) / "renders" / "still")

    world = scene.world or module.data.worlds.new("FITME_World")
    scene.world = world
    world.use_nodes = True
    background = world.node_tree.nodes.get("Background")
    if background:
        background.inputs[0].default_value = (0.045, 0.048, 0.055, 1.0)
        background.inputs[1].default_value = 1.0
    _hdri(world, report)
    _studio_lights(report)

    report.details["render"] = {"samples": samples, "device": scene.cycles.device}
    return report.details["render"]


def _hdri(world, report: Report) -> None:
    path = os.environ.get("FITME_HDRI")
    if not path or not Path(path).is_file():
        report.info("world: neutral studio backdrop (set FITME_HDRI to a Poly Haven .hdr for IBL)")
        return
    module = bpy()
    tree = world.node_tree
    env = tree.nodes.new("ShaderNodeTexEnvironment")
    env.image = module.data.images.load(path)
    background = tree.nodes.get("Background")
    tree.links.new(env.outputs[0], background.inputs[0])
    report.info(f"world: HDRI {Path(path).name}")


def _studio_lights(report: Report) -> None:
    module = bpy()
    existing = [o for o in module.data.objects if o.type == "LIGHT"]
    if existing:
        return
    rig = [
        ("Key", (1.8, -2.4, 2.6), 900.0, 1.6),
        ("Fill", (-2.4, -1.8, 1.8), 350.0, 2.2),
        ("Rim", (0.6, 2.6, 2.4), 650.0, 1.2),
    ]
    for name, location, power, size in rig:
        light_data = module.data.lights.new(f"FITME_{name}", type="AREA")
        light_data.energy = power
        light_data.size = size
        light = module.data.objects.new(f"FITME_{name}", light_data)
        light.location = location
        module.context.collection.objects.link(light)
        _aim_at(light, (0.0, 0.0, 1.05))
    report.info("lights: 3-point area rig (key/fill/rim)")


def _aim_at(obj, point) -> None:
    from mathutils import Vector  # type: ignore

    direction = Vector(point) - obj.location
    obj.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def apply_fabric_materials(workspace: str | Path, report: Report) -> dict:
    """Principled BSDF per panel, calibrated from the fabric profile."""
    module = bpy()
    fabric = load_json(job_path(Path(workspace), "fabric"))
    shading = fabric.get("shading", {})
    material = module.data.materials.new(f"FITME_Fabric_{fabric['material']}")
    material.use_nodes = True
    tree = material.node_tree
    principled = tree.nodes.get("Principled BSDF")
    if principled is None:
        report.warn("no Principled BSDF; skipping fabric shading")
        return {"material": None}

    colour = shading.get("base_color_hint", [0.8, 0.8, 0.78])
    set_input(principled, "Base Color", (*colour, 1.0), report)
    set_input(principled, "Roughness", shading.get("roughness", 0.7), report)
    set_input(principled, "Sheen Weight", shading.get("sheen", 0.25), report)
    set_input(principled, "Sheen Roughness", shading.get("sheen_roughness", 0.35), report)
    if "alpha" in shading:
        set_input(principled, "Alpha", shading["alpha"], report)
        material.blend_method = "BLEND" if hasattr(material, "blend_method") else material.blend_method

    # micro-detail: a fine weave bump (procedural, so no external texture dependency)
    noise = tree.nodes.new("ShaderNodeTexNoise")
    noise.inputs["Scale"].default_value = 420.0 if fabric["gsm"] > 200 else 700.0
    noise.inputs["Detail"].default_value = 6.0
    bump = tree.nodes.new("ShaderNodeBump")
    bump.inputs["Strength"].default_value = min(0.35, 0.08 + fabric["gsm"] / 4000.0)
    tree.links.new(noise.outputs["Fac"], bump.inputs["Height"])
    tree.links.new(bump.outputs["Normal"], principled.inputs["Normal"])

    count = 0
    for obj in module.data.objects:
        if obj.type == "MESH" and obj.name.startswith("FITME_") and "Stitch" not in obj.name:
            obj.data.materials.clear()
            obj.data.materials.append(material)
            count += 1
    report.details["materials"] = {"material": material.name, "objects": count}
    report.info(f"materials: {material.name} on {count} objects")
    return report.details["materials"]


def _cameras(report: Report) -> list:
    module = bpy()
    scene = module.context.scene
    target = module.data.objects.new("FITME_LookAt", None)
    target.location = (0.0, 0.0, 1.0)
    module.context.collection.objects.link(target)

    cameras = []
    for name, angle in (("front", 0.0), ("back", math.pi), ("three_quarter", math.radians(35))):
        camera_data = module.data.cameras.new(f"FITME_Cam_{name}")
        camera_data.lens = 85.0
        camera = module.data.objects.new(f"FITME_Cam_{name}", camera_data)
        radius = 4.2
        camera.location = (radius * math.sin(angle), -radius * math.cos(angle), 1.15)
        module.context.collection.objects.link(camera)
        constraint = camera.constraints.new("TRACK_TO")
        constraint.target = target
        constraint.track_axis = "TRACK_NEGATIVE_Z"
        constraint.up_axis = "UP_Y"
        cameras.append(camera)
    scene.camera = cameras[0]
    report.details["cameras"] = [c.name for c in cameras]
    return cameras


def render_stills(workspace: str | Path, report: Report, samples: int = 512, device: str = "GPU") -> dict:
    module = bpy()
    workspace = Path(workspace)
    setup_render(workspace, report, samples=samples, device=device)
    apply_fabric_materials(workspace, report)
    cameras = _cameras(report)
    out_dir = workspace / "renders"
    out_dir.mkdir(parents=True, exist_ok=True)

    scene = module.context.scene
    scene.frame_set(scene.frame_end)  # settled pose
    written = []
    for camera in cameras:
        scene.camera = camera
        path = out_dir / f"{camera.name.replace('FITME_Cam_', '')}.png"
        scene.render.filepath = str(path)
        try:
            module.ops.render.render(write_still=True)
            written.append(str(path))
        except RuntimeError as exc:
            report.warn(f"render failed for {camera.name}: {exc}")
    report.details["stills"] = written
    report.info(f"renders: {len(written)} still(s) in renders/")
    return {"stills": written}


def render_walk_video(
    workspace: str | Path, report: Report, fps: int = 24, resolution_pct: int = 60
) -> dict:
    """Render the walk frames, then encode ``walk.mp4`` with ffmpeg."""
    module = bpy()
    workspace = Path(workspace)
    setup_render(workspace, report)
    apply_fabric_materials(workspace, report)
    cameras = _cameras(report)
    scene = module.context.scene
    scene.camera = cameras[0]
    scene.render.resolution_percentage = resolution_pct
    scene.render.fps = fps
    frames_dir = workspace / "renders" / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    scene.render.filepath = str(frames_dir / "walk_")

    target = workspace / "walk.mp4"
    ffmpeg = shutil.which("ffmpeg")
    if ffmpeg is None:
        report.warn("ffmpeg not on PATH: frames rendered but walk.mp4 was not encoded")
    try:
        module.ops.render.render(animation=True)
    except RuntimeError as exc:
        report.warn(f"animation render failed: {exc}")
        return {"path": None}

    if ffmpeg:
        command = [
            ffmpeg, "-y", "-framerate", str(fps),
            "-i", str(frames_dir / "walk_%04d.png"),
            "-c:v", "libx264", "-pix_fmt", "yuv420p", "-crf", "20",
            str(target),
        ]
        completed = subprocess.run(command, capture_output=True, text=True)
        if completed.returncode != 0:
            report.warn(f"ffmpeg failed: {completed.stderr.strip()[:300]}")
        else:
            report.info(f"video: {target.name}")
    report.details["video"] = {"path": str(target) if target.is_file() else None, "fps": fps}
    return report.details["video"]


# ---------------------------------------------------------------------------
# Tension map
# ---------------------------------------------------------------------------
def render_tension_map(workspace: str | Path, report: Report, size: int = 1024) -> dict:
    """Rasterise per-vertex stretch (deformed vs rest) into ``tension_map.png``.

    Strain is measured per edge as ``|deformed| / |rest|``, pushed to vertices,
    then rasterised front-on with a blue->red ramp. This is the same signal the
    solver uses to complain, so the map is a debugging tool as well as a render.
    """
    module = bpy()
    workspace = Path(workspace)
    target = workspace / "tension_map.png"
    depsgraph = module.context.evaluated_depsgraph_get()

    triangles: list[tuple[list, list]] = []  # (screen coords, strain)
    for obj in [o for o in module.data.objects if o.type == "MESH" and o.name.startswith("FITME_")]:
        evaluated = obj.evaluated_get(depsgraph)
        deformed = evaluated.to_mesh()
        rest = obj.data
        if len(deformed.vertices) != len(rest.vertices):
            evaluated.to_mesh_clear()
            continue
        rest_edges = [(e.vertices[0], e.vertices[1]) for e in rest.edges]
        stretch = [1.0] * len(rest.vertices)
        counts = [0] * len(rest.vertices)
        for a, b in rest_edges:
            rest_len = (rest.vertices[a].co - rest.vertices[b].co).length
            if rest_len < 1e-9:
                continue
            def_len = (deformed.vertices[a].co - deformed.vertices[b].co).length
            ratio = def_len / rest_len
            for index in (a, b):
                stretch[index] += ratio
                counts[index] += 1
        values = [
            (stretch[i] / max(1, counts[i])) for i in range(len(rest.vertices))
        ]
        xs = [v.co.x for v in rest.vertices]
        zs = [v.co.z for v in rest.vertices]
        x_min, x_max = min(xs), max(xs)
        z_min, z_max = min(zs), max(zs)
        span = max(x_max - x_min, z_max - z_min, 1e-6)
        for polygon in deformed.polygons:
            verts = list(polygon.vertices)
            if len(verts) < 3:
                continue
            screen = []
            strain = []
            for index in verts:
                co = rest.vertices[index].co
                screen.append(
                    (
                        ((co.x - x_min) / span + 0.5) * size,
                        ((co.z - z_min) / span + 0.5) * size,
                    )
                )
                strain.append(values[index])
            triangles.append((screen, strain))
        evaluated.to_mesh_clear()

    if not triangles:
        report.warn("tension map: no garment geometry to measure")
        return {"path": None}

    pixels = [0.06, 0.07, 0.09, 1.0] * (size * size)
    for screen, strain in triangles:
        _raster_triangle(pixels, size, screen, strain)
    image = module.data.images.new("FITME_TensionMap", width=size, height=size, alpha=True)
    image.pixels = pixels
    image.filepath_raw = str(target)
    image.file_format = "PNG"
    image.save()
    report.info("tension map: tension_map.png")
    return {"path": str(target)}


def _raster_triangle(pixels, size, screen, strain) -> None:
    (x0, y0), (x1, y1), (x2, y2) = screen[:3]
    s0, s1, s2 = (strain + strain)[:3]
    min_x = max(0, int(min(x0, x1, x2)))
    max_x = min(size - 1, int(max(x0, x1, x2)) + 1)
    min_y = max(0, int(min(y0, y1, y2)))
    max_y = min(size - 1, int(max(y0, y1, y2)) + 1)
    denominator = (y1 - y2) * (x0 - x2) + (x2 - x1) * (y0 - y2)
    if abs(denominator) < 1e-9:
        return
    for py in range(min_y, max_y + 1):
        for px in range(min_x, max_x + 1):
            w0 = ((y1 - y2) * (px - x2) + (x2 - x1) * (py - y2)) / denominator
            w1 = ((y2 - y0) * (px - x2) + (x0 - x2) * (py - y2)) / denominator
            w2 = 1.0 - w0 - w1
            if w0 < -0.01 or w1 < -0.01 or w2 < -0.01:
                continue
            value = w0 * s0 + w1 * s1 + w2 * s2
            r, g, b = _ramp(value)
            offset = 4 * (py * size + px)
            pixels[offset : offset + 4] = [r, g, b, 1.0]


def _ramp(value: float) -> tuple[float, float, float]:
    """Blue (relaxed) -> green -> red (strained) ramp around 1.0."""
    t = min(1.0, max(0.0, (value - 0.94) / 0.16))
    if t < 0.5:
        k = t / 0.5
        return (0.1 + 0.1 * k, 0.25 + 0.6 * k, 0.9 - 0.5 * k)
    k = (t - 0.5) / 0.5
    return (0.2 + 0.8 * k, 0.85 - 0.6 * k, 0.4 - 0.35 * k)
