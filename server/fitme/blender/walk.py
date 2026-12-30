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


def half_vertical_fov(lens_mm: float, pixels: tuple[int, int],
                      sensor_mm: float = 36.0) -> float:
    """The camera's vertical half field of view, from the lens and the render size.

    Blender's AUTO sensor fit spans the sensor across the wider render dimension, so
    the vertical angle follows the aspect ratio: a 50 mm lens on 1920x1080 sees about
    11.2 degrees above and below the view axis.
    """
    w, h = float(pixels[0]), float(pixels[1])
    sensor_h = sensor_mm * h / w
    return float(np.arctan(sensor_h / (2.0 * max(lens_mm, 1.0))))


def frame_offset(offset, stature: float, half_fov: float,
                 aim_height: float | None = None, margin: float = 0.92):
    """The camera offset that keeps the whole avatar inside the vertical field of view.

    Keeps the cut's direction; grows the distance until the head and the feet both sit
    within `margin` of the half field of view around the aim point. Never moves the
    camera closer than the given offset. A pure-math helper so the framing is testable
    without Blender: aiming at the chest (0.37 * stature) put the head outside the
    frame on the higher cuts, and the QC pull-back could not fix it.
    """
    v = np.asarray(offset, dtype=float)
    n = float(np.linalg.norm(v))
    if n < 1e-9:
        return v
    direction = v / n
    aim = 0.5 * stature if aim_height is None else float(aim_height)
    limit = half_fov * margin
    head = np.array([0.0, 0.0, stature])
    feet = np.array([0.0, 0.0, 0.0])

    def fits(k: float) -> bool:
        cam = k * direction                    # camera position, relative to the root
        target = np.array([0.0, 0.0, aim]) - cam
        nt = float(np.linalg.norm(target))
        if nt < 1e-9:
            return False
        for p in (head, feet):
            w = p - cam
            nw = float(np.linalg.norm(w))
            if nw < 1e-9:
                continue
            cosang = float(np.dot(target, w) / (nt * nw))
            if np.arccos(np.clip(cosang, -1.0, 1.0)) > limit:
                return False
        return True

    if fits(n):
        return v
    hi = 16.0 * max(n, 1.0)
    if not fits(hi):
        return direction * hi                  # even the widest step cannot frame it
    lo = n
    for _ in range(40):
        mid = 0.5 * (lo + hi)
        if fits(mid):
            hi = mid
        else:
            lo = mid
    return direction * hi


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


# ---------------------------------------------------------------- the garment's own cut and colours


def walk_cut(spec, body, worn, job: dict) -> tuple:
    """The garment the fit actually made: same cut frames, same ease.

    Anything missing (older jobs, hand-written ones) is rebuilt with the same careful
    sizing the fit uses — cut for the closest standard size, or tailored with ease — so
    the walk never cuts the garment tight on the bare body (that tore the cloth).
    Returns (frames, ease, extra_ease_m, note).
    """
    ease = job.get("ease") if isinstance(job.get("ease"), dict) else None
    mode = str(job.get("fit_mode") or "auto_size_tier")
    if mode not in ("auto_size_tier", "custom_tailored"):
        mode = "auto_size_tier"  # hand-written jobs may say anything — size tiers are safe
    note: dict = {"source": "fit", "mode": mode, "extra_ease_cm": float(job.get("ease_boost_cm") or 0.0)}
    frames = None
    cuts = [p for p in (job.get("cut") or []) if Path(p).exists()]
    if cuts and len(cuts) == len(spec.ordered()):
        try:
            frames = [frame_for_body(p) for p in cuts]
        except Exception:
            frames = None
    if frames is None:
        note["source"] = "rebuilt"
        try:
            from fitme.fitting import plan as make_plan

            shape = getattr(body, "shape", None)
            sex = str(getattr(shape, "sex", "female") or "female")
            age = float(getattr(shape, "age", 30.0) or 30.0)
            pl = make_plan(spec, worn, mode, sex, age)
            frames = pl.cut_frames()
            if ease is None and pl.ease is not None:
                ease = pl.ease
        except Exception as e:  # never crash the walk over a sizing shortcut
            note["source"] = "body"
            note["fault"] = f"{type(e).__name__}: {e}"[:200]
            frames = worn
    return frames, ease, max(0.0, float(job.get("ease_boost_cm") or 0.0)) / 100.0, note


def frame_for_body(path):
    """A saved cut body, as the pattern frame the cutter works in."""
    from fitme.body.model import Body
    from fitme.garment.outfit import frame_for

    return frame_for(Body.load(path))


def cloth_health(rows: list[dict]) -> list[dict]:
    """The per-piece stretch story of a bake, kept in the job's check.json."""
    return [{"piece": r.get("piece"), "exploded": bool(r.get("exploded")),
             "measured": bool(r.get("measured", True)),
             "stretch_median": r.get("stretch_median"), "stretch_p95": r.get("stretch_p95"),
             "stretch_max": r.get("stretch_max")} for r in rows or []]


def save_looks(cache_dir, built, spec, body) -> Path:
    """The garment's real colours, saved with the bake so the walk video wears them.

    Per cloth: its piece's look (colour, pattern), fabric and flat-pattern coordinates —
    everything the render needs to paint the garment the way the fitted view does."""
    folder = Path(cache_dir)
    folder.mkdir(parents=True, exist_ok=True)
    ordered = spec.ordered()
    k = float(body.stature / 1.7)
    meta, uv = [], {}
    for i, c in enumerate(built.cloths):
        p = ordered[built.piece_of[i]]
        knit = p.fabric.value in ("jersey", "wool", "fleece") \
            or getattr(p, "collar", "") in ("rib", "polo")
        meta.append({"name": c.name, "look": p.look.model_dump(mode="json"),
                     "fabric": p.fabric.value, "across": bool(knit), "k": k,
                     "panels": list(c.panels)})
        uv[f"flat_{i}"] = np.asarray(c.flat, np.float32)
        uv[f"panel_{i}"] = np.asarray(c.panel, np.int16)
    np.savez_compressed(folder / "looks_uv.npz", **uv)
    path = folder / "looks.json"
    path.write_text(json.dumps({"schema_version": "1.0", "cloths": meta}, indent=1))
    return path


def load_looks(cache_dir) -> list[dict] | None:
    """The saved garment looks of a cache, or None for a cache baked before colours."""
    try:
        folder = Path(cache_dir)
        doc = json.loads((folder / "looks.json").read_text())
        uv = np.load(folder / "looks_uv.npz")
        out = []
        for i, m in enumerate(doc["cloths"]):
            out.append(m | {"flat": uv[f"flat_{i}"].astype(float),
                            "panel": uv[f"panel_{i}"].astype(int)})
        return out
    except Exception:
        return None


def looks_from_spec(spec: dict | None, n: int, stature: float) -> list[dict] | None:
    """Colours straight from a GarmentSpec, for caches baked before looks were saved.

    Base colour and fabric surface only — the flat pattern coordinates are not in old
    caches, so patterns cannot be drawn. None when the counts do not line up."""
    try:
        from fitme.garment.spec import GarmentSpec

        if not spec:
            return None
        pieces = GarmentSpec.model_validate(spec).ordered()
        if len(pieces) != n:
            return None
        k = float(stature / 1.7)
        return [{"name": p.name, "look": p.look.model_dump(mode="json"),
                 "fabric": p.fabric.value, "across": False, "k": k, "panels": None}
                for p in pieces]
    except Exception:
        return None


def _safe(name: str) -> str:
    return "".join(c if c.isalnum() or c in "-_" else "_" for c in name)[:60]


def _linear_colour(colour: str) -> tuple[float, float, float, float]:
    """Blender wants light, not the screen values people write colours in."""
    from fitme.garment.paint import rgb

    c = rgb(colour).astype(float)
    c = np.where(c <= 0.04045, c / 12.92, ((c + 0.055) / 1.055) ** 2.4)
    return (*c.tolist(), 1.0)


def _fabric_surface(shader, fabric_value: str) -> None:
    """The real fabric's finish: cotton matte, silk shines, denim dull."""
    from fitme.garment.fabrics import PRESETS
    from fitme.garment.spec import Fabric

    f = PRESETS[Fabric(fabric_value)]
    shader.inputs["Roughness"].default_value = f.roughness
    try:
        shader.inputs["Sheen Weight"].default_value = f.sheen
        shader.inputs["Sheen Roughness"].default_value = 0.4
    except KeyError:
        pass  # a Principled without sheen inputs still gets the roughness


def _garment_material(o, look_doc: dict, tmp: Path) -> None:
    """Dress one cloth mesh in its real colours: the pattern painted on the flat
    panels, the fabric's weave as fine bump, its own roughness and sheen.

    `look_doc` is one entry of the cache's looks (see save_looks). Without flat
    pattern coordinates only the base colour and fabric surface are applied."""
    import bpy
    from PIL import Image

    from fitme.blender.common import load_image, set_uv
    from fitme.garment.fabrics import PRESETS
    from fitme.garment.paint import Canvas, Layout, weave
    from fitme.garment.spec import Fabric, Look

    look = Look(**(look_doc.get("look") or {}))
    fabric = Fabric(look_doc.get("fabric") or "cotton")
    m = bpy.data.materials.new(f"{o.name} colour")
    m.use_nodes = True
    m.use_backface_culling = False
    nodes, links = m.node_tree.nodes, m.node_tree.links
    shader = nodes["Principled BSDF"]
    _fabric_surface(shader, fabric.value)
    flat = look_doc.get("flat")
    panels = look_doc.get("panels")
    if flat is not None and panels:
        flat = np.asarray(flat, float)
        panel = np.asarray(look_doc["panel"], int)
        boxes: dict[str, tuple[float, float, float, float]] = {}
        for pi, pname in enumerate(panels):
            sel = panel == pi
            if not sel.any():
                continue
            xy = flat[sel].reshape(-1, 2)
            lo, hi = xy.min(0), xy.max(0)
            boxes[str(pname)] = (float(lo[0]), float(lo[1]), float(hi[0]), float(hi[1]))
        if boxes:
            layout = Layout.pack(boxes)
            sheet = Image.new("RGB", layout.size)
            for pi, pname in enumerate(panels):
                if str(pname) not in layout.place:
                    continue
                left, top, _, _, w, h = layout.place[str(pname)]
                c = Canvas(boxes[str(pname)], layout.density, (w, h))
                c.cloth(look, fabric, across=bool(look_doc.get("across")),
                        k=float(look_doc.get("k") or 1.0), seed=17 * pi + 3,
                        plain=str(pname) == "trim")
                sheet.paste(Image.fromarray((np.clip(c.rgb, 0, 1) * 255).round().astype(np.uint8)),
                            (left, top))
            tmp.mkdir(parents=True, exist_ok=True)
            sheet_file = tmp / f"{_safe(o.name)}.png"
            sheet.save(sheet_file)
            base = nodes.new("ShaderNodeTexImage")
            base.image = load_image(str(sheet_file))
            links.new(base.outputs["Color"], shader.inputs["Base Color"])
            uv = np.zeros(flat.shape, float)
            for pi, pname in enumerate(panels):
                sel = panel == pi
                if not sel.any() or str(pname) not in layout.place:
                    continue
                uv[sel] = layout.uv(str(pname), flat[sel])
            set_uv(o, uv.reshape(-1, 2), "UVMap")
            preset = PRESETS[fabric]
            weave_img, metres = weave(preset.weave, preset.weave_scale, preset.bump)
            wfile = tmp / f"weave_{preset.weave}_{fabric.value}.png"
            if not wfile.exists():
                weave_img.save(wfile)
            where = nodes.new("ShaderNodeUVMap")
            where.uv_map = "weave"
            fine = nodes.new("ShaderNodeTexImage")
            fine.image = load_image(str(wfile), data=True)
            links.new(where.outputs["UV"], fine.inputs["Vector"])
            bump = nodes.new("ShaderNodeNormalMap")
            bump.uv_map = "weave"
            links.new(fine.outputs["Color"], bump.inputs["Color"])
            links.new(bump.outputs["Normal"], shader.inputs["Normal"])
            set_uv(o, flat.reshape(-1, 2) / metres, "weave")
        else:
            shader.inputs["Base Color"].default_value = _linear_colour(look.colour)
    else:
        shader.inputs["Base Color"].default_value = _linear_colour(look.colour)
    o.data.materials.append(m)


def _flat(o, colour: tuple[float, float, float], roughness: float = 0.85):
    import bpy

    m = bpy.data.materials.new(o.name)
    m.use_nodes = True
    shader = m.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*colour, 1)
    shader.inputs["Roughness"].default_value = roughness
    o.data.materials.append(m)


def _cube(name: str, location, scale, colour, roughness: float = 0.9):
    """A simple box: pillars, trusses, the raised walkway, colonnade columns."""
    import bpy

    bpy.ops.mesh.primitive_cube_add(size=1, location=location)
    o = bpy.context.object
    o.name = name
    o.scale = scale
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    _flat(o, tuple(colour), roughness)
    return o


def _light(scene, name: str, kind: str, energy: float, colour=(1.0, 1.0, 1.0), **kw):
    import bpy

    light = bpy.data.lights.new(name, kind)
    light.energy = energy
    light.color = colour
    for k, v in kw.items():
        setattr(light, k, v)
    o = bpy.data.objects.new(name, light)
    scene.collection.objects.link(o)
    return o


def _lighting(scene, preset: str) -> None:
    """The stage's lighting: soft studio light, high-contrast spots and rims, or
    natural dusk skylight with warm architectural uplights."""
    import numpy as np

    from fitme.blender import studio

    if preset == "spot_rim":
        # high-contrast top-down spotlights and directional rim lights
        for x, tilt in ((-3.0, 8), (0.0, 0), (3.0, -8)):
            o = _light(scene, "spot", "SPOT", 2400.0, (0.95, 0.97, 1.0),
                       spot_size=np.radians(44), spot_blend=0.4)
            o.location = (x * 1.6, -1.2, 6.5)
            o.rotation_euler = (np.radians(tilt + 6), 0, 0)
        for turn, power in ((160, 1400.0), (-150, 1000.0)):
            rim = _light(scene, "rim", "AREA", power, (1.0, 0.92, 0.82), size=3.0)
            rim.location = (np.cos(np.radians(turn)) * 6.0, np.sin(np.radians(turn)) * 6.0, 2.6)
            rim.rotation_euler = (np.radians(65), 0, np.radians(turn + 180))
    elif preset == "natural_sky":
        # soft directional dusk skylight plus warm uplights along the colonnades
        sun = _light(scene, "dusk sun", "SUN", 2.2, (1.0, 0.90, 0.78), angle=np.radians(6))
        sun.rotation_euler = (np.radians(74), 0, np.radians(140))
        for x in (-9.0, -4.5, 4.5, 9.0):
            up = _light(scene, "uplight", "POINT", 260.0, (1.0, 0.72, 0.42),
                        shadow_soft_size=0.4)
            up.location = (x, 11.5, 0.25)
    else:
        studio.three_point()  # large diffused key, fill and rim — the softbox studio


def _background(scene, p: dict) -> None:
    """World and set dressing: plain colour, a curved white cyclorama, a dark
    warehouse with pillars and trusses, or an open-air dusk colonnade."""
    import bpy
    import numpy as np

    style = str(p.get("background_style", "plain"))
    bg = tuple(p.get("background", (0.42, 0.43, 0.45)))
    world = bpy.data.worlds.new("stage")
    world.use_nodes = True
    nodes, links = world.node_tree.nodes, world.node_tree.links
    back = nodes["Background"]
    if style == "outdoor":
        # natural dusk sky: a sky texture, warm at the horizon, cool overhead
        sky = nodes.new("ShaderNodeTexSky")
        try:
            sky.sky_type = "NISHITA"
            sky.sun_elevation = np.radians(9.0)
            sky.sun_rotation = np.radians(140.0)
            sky.sun_intensity = 0.25
        except Exception:
            pass
        links.new(sky.outputs["Color"], back.inputs["Color"])
        back.inputs["Strength"].default_value = float(p.get("background_strength", 1.0)) * 0.35
        # a minimalist stone colonnade along the far side, dark against the sky
        for i, x in enumerate(np.linspace(-10.0, 10.0, 6)):
            _cube(f"column {i}", (float(x), 13.0, 3.2), (0.55, 0.55, 6.4),
                  (0.36, 0.33, 0.30), 0.8)
        _cube("colonnade beam", (0.0, 13.0, 6.6), (22.0, 0.8, 0.5), (0.36, 0.33, 0.30), 0.8)
    else:
        back.inputs[0].default_value = (*bg, 1)
        back.inputs[1].default_value = float(p.get("background_strength", 0.6))
        if style == "cyclorama":
            # the curved, uninterrupted cyclorama wall all around, so every camera angle
            # sees the seamless sweep fading to soft grey at the perimeter. The wall is
            # camera-only: it must never block the studio lights or the sky.
            bpy.ops.mesh.primitive_cylinder_add(vertices=96, radius=26.0, depth=14.0,
                                                location=(0, 0, 6.0))
            wall = bpy.context.object
            wall.name = "cyclorama"
            import bmesh

            bm = bmesh.new()
            bm.from_mesh(wall.data)
            for f in bm.faces:
                f.normal_flip() if f.normal.dot(f.calc_center_median()) < 0 else None
            bm.to_mesh(wall.data)
            bm.free()
            for poly in wall.data.polygons:
                poly.use_smooth = True
            _flat(wall, bg, 0.95)
            wall.visible_shadow = False
            wall.visible_diffuse = False
            wall.visible_transmission = False
            wall.visible_volume_scatter = False
        elif style == "industrial":
            # deep shadowy warehouse: raw concrete pillars and overhead steel trusses,
            # falling away into near-black negative space
            dark = tuple(min(c * 2.6, 0.12) for c in bg)
            for i, x in enumerate(np.linspace(-12.0, 12.0, 5)):
                _cube(f"pillar {i}", (float(x), 9.0, 3.5), (0.9, 0.9, 7.0), dark, 0.95)
                _cube(f"pillar far {i}", (float(x) + 2.0, -11.0, 3.5), (0.9, 0.9, 7.0), dark, 0.95)
            for i, x in enumerate(np.linspace(-9.0, 9.0, 4)):
                _cube(f"truss {i}", (float(x), 0.0, 6.2), (0.25, 22.0, 0.25),
                      (0.05, 0.05, 0.06), 0.6)
            for i, y in enumerate(np.linspace(-8.0, 8.0, 3)):
                _cube(f"truss bar {i}", (0.0, float(y), 6.35), (20.0, 0.2, 0.2),
                      (0.05, 0.05, 0.06), 0.6)
    scene.world = world
    scene.render.film_transparent = False
    haze = float(p.get("haze", 0.0))
    if haze > 0:
        # faint atmospheric depth: a thin scattering volume around the ramp (its render
        # cost is measured and reported; the default stages keep it light)
        bpy.ops.mesh.primitive_cube_add(size=1, location=(0, 0, 3.5))
        vol = bpy.context.object
        vol.name = "haze"
        vol.scale = (30.0, 30.0, 7.5)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        m = bpy.data.materials.new("haze")
        m.use_nodes = True
        m.node_tree.nodes.remove(m.node_tree.nodes["Principled BSDF"])
        scatter = m.node_tree.nodes.new("ShaderNodeVolumeScatter")
        scatter.inputs["Density"].default_value = 0.005 * haze
        scatter.inputs["Anisotropy"].default_value = 0.3
        m.node_tree.links.new(scatter.outputs["Volume"],
                              m.node_tree.nodes["Material Output"].inputs["Volume"])
        vol.data.materials.append(m)


def _scene(stage: dict | None = None):
    """Build the ramp stage a walk is filmed on.

    `stage` is a cached ramp-walk stage (fitme.rampwalk): floor material, background
    style (plain / cyclorama / industrial / outdoor), lighting preset, lens and camera
    physics all come from its params, so a job reuses a built stage instead of
    generating one. Without a stage the classic grey ramp appears."""
    import bpy

    from fitme.blender.common import reset

    p = (stage or {}).get("params") or {}
    scene = reset(24)
    style = str(p.get("background_style", "plain"))
    colour = tuple(p.get("floor_colour", (0.42, 0.43, 0.45)))
    rough = float(p.get("floor_roughness", 0.9))
    if style == "outdoor":
        # a slightly raised, narrow stone walkway over a thin still sheet of dark water
        _cube("ramp walkway", (40.0, 0.0, -0.05),
              (float(p.get("floor_length", 120.0)), float(p.get("floor_width", 3.2)), 0.12),
              colour, rough)
        bpy.ops.mesh.primitive_plane_add(size=1, location=(40, 0, -0.13))
        water = bpy.context.object
        water.name = "water"
        water.scale = (float(p.get("floor_length", 120.0)),
                       float(p.get("floor_width", 3.2)) * 6.0, 1)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        _flat(water, (0.016, 0.024, 0.032), 0.04)  # dark, still, mirror-like
    else:
        bpy.ops.mesh.primitive_plane_add(size=1, location=(40, 0, 0))
        floor = bpy.context.object
        floor.name = "ramp"
        floor.scale = (float(p.get("floor_length", 120.0)), float(p.get("floor_width", 12.0)), 1)
        bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
        _flat(floor, colour, rough)
    _lighting(scene, str(p.get("lighting", "studio_soft")))
    _background(scene, p)
    cam_data = bpy.data.cameras.new("camera")
    cam_data.lens = float(p.get("lens_mm", 50.0))
    if p.get("dof"):
        # shallow depth of field: the avatar razor-sharp, the background in soft bokeh
        cam_data.dof.use_dof = True
        cam_data.dof.aperture_fstop = float(p.get("f_stop", 2.8))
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
                budget_s: float = 0.0, stage: dict | None = None,
                spec: dict | None = None) -> dict:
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
    fps = int(gait.fps) // every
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
    # The garment wears its real colours: the bake saved every piece's look (colour,
    # pattern, fabric) with the cache. Caches baked before colours — and old caches
    # whose spec lines up — still get their base colour and fabric surface; only a
    # cache with nothing known stays light grey.
    looks = load_looks(folder)
    if looks is None and spec:
        looks = looks_from_spec(spec, len(faces), body.stature)
    if looks is not None and len(looks) != len(faces):
        looks = None  # a look per cloth or none at all — never mis-coloured pieces
    materials_dir = Path(out_dir).parent / "materials"
    cloth_os = []
    for i, (name, f) in enumerate(faces.items()):
        # The cache holds garment positions in metres, exactly as the bake measured
        # them — dividing by 1000 here once shrank every garment to 1/1000 size and
        # the walk video came out with a naked avatar.
        o = new_mesh(name, np.asarray(arrays[name][0]), f)
        coloured = False
        if looks is not None:
            try:
                _garment_material(o, looks[i], materials_dir)
                coloured = True
            except Exception:
                coloured = False
        if not coloured:
            _flat(o, (0.85, 0.85, 0.88), 0.6)  # nothing known: light grey reads in motion
        cloth_os.append((o, arrays[name]))

    meta = load_meta(folder)
    first_time = float(meta.get("first_time", 0.0))
    gait.clip = (first_time, first_time + (cached - 1) / gait.fps)  # the ending plays here
    # The cameras frame the avatar, not a fixed height: the aim sits at the figure's
    # vertical centre and every cut's distance is grown until the head and the feet
    # both fit the lens's vertical field of view. A tall body or a high camera angle
    # needs the same shot from further away, otherwise the head or feet land outside
    # the frame and the whole render runs a second time to fix it.
    stature_scale = float(np.clip(body.stature / 1.72, 0.55, 1.6))
    # the stage's camera physics: telephoto compression steps back with a long lens,
    # the low-angle shot drops down to catch the water reflection below the avatar
    stage_params = (stage or {}).get("params") or {}
    cam_style = str(stage_params.get("camera_style", "eye_level"))
    telephoto = 1.35 if cam_style == "telephoto" else 1.0
    low_angle = 0.42 if cam_style == "low_angle" else 1.0
    aim_height = 0.5 * body.stature * (0.72 if cam_style == "low_angle" else 1.0)
    half_fov = half_vertical_fov(float(cam.data.lens), pixels)

    def root_at(step: int) -> Vector:
        return Vector(gait.pose(first_time + step / gait.fps)[1])

    written = []
    wanted = (None if frame_spans is None
              else [(int(a), int(b)) for a, b in frame_spans])
    # Persist sampled geometry framing across partial cut repairs. Unlike image
    # differencing this excludes cyclorama shadows, stage lines and reflections.
    metrics_path = Path(out_dir) / "framing.json"
    framing = {}
    if wanted is not None and metrics_path.is_file():
        try:
            framing = json.loads(metrics_path.read_text())
        except (OSError, ValueError):
            framing = {}
    framing_samples = set()
    for segment in plan:
        framing_samples.update(np.linspace(segment.first, segment.last - 1,
                                          min(3, segment.last - segment.first)).astype(int))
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
            # These cuts repeatedly clipped tall figures at the default distance.
            # Keep the existing per-cut QC and repair path as the final authority,
            # and frame the whole avatar geometrically (main): the cut's direction
            # is kept, the distance grows until the head and the feet both fit
            # the vertical field of view.
            framing_margin = 1.15 if seg.cut.name in ("side_profile", "rear_walk_away") else 1.0
            artistic = Vector(seg.cut.offset) * framing_margin * stature_scale * telephoto
            artistic.z *= low_angle
            framed = frame_offset(artistic, body.stature, half_fov, aim_height)
            offset = Vector(framed) * float(distance_scale)
            cam.location = Vector(base) + offset
            target = Vector(root) + Vector((0, 0, aim_height))
            cam.rotation_euler = (target - cam.location).to_track_quat("-Z", "Y").to_euler()
            if f in framing_samples:
                bpy.context.view_layer.update()
                projection = np.asarray(cam.calc_matrix_camera(
                    bpy.context.evaluated_depsgraph_get(), x=pixels[0], y=pixels[1],
                    scale_x=1.0, scale_y=1.0), dtype=float)
                view = np.asarray(cam.matrix_world.inverted(), dtype=float)
                all_verts = np.concatenate([verts] + [np.asarray(arr[step]) for _, arr in cloth_os])
                hom = np.column_stack((all_verts, np.ones(len(all_verts))))
                clip = hom @ (projection @ view).T
                if np.all(clip[:, 3] > 1e-6):
                    xy = clip[:, :2] / clip[:, 3, None]
                    framing[str(f)] = {"left": float(xy[:, 0].min()), "right": float(xy[:, 0].max()),
                                       "bottom": float(xy[:, 1].min()), "top": float(xy[:, 1].max())}
                else:
                    framing[str(f)] = {"behind_camera": True}
            if cam.data.dof.use_dof:
                # the shallow-focus stages keep the avatar razor-sharp at any distance
                cam.data.dof.focus_distance = float((target - cam.location).length)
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
    metrics_path.parent.mkdir(parents=True, exist_ok=True)
    metrics_path.write_text(json.dumps(framing))
    return {
        "schema_version": "1.0",
        "geometry_framing": framing,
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
    walk_type = job.get("walk_type")
    from fitme.body.reference import ReferenceWalk, is_reference

    if walk_type and is_reference(str(walk_type)):
        # a Dress.abc reference walk (owner, 24 Dec): the measured route, pivot turn and
        # speed profile drive the body — the style alone would walk a generic ramp
        gait = ReferenceWalk(body, str(walk_type), 24)
    else:
        gait = Gait(body, walk_type or "auto", 24,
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
                   "walk_type": {"type_id": getattr(getattr(gait, "gait", gait), "preset", "auto"),
                                 "reused": isinstance(cached_style, dict)}}

    if job.get("phase", "render") == "bake":
        spec = GarmentSpec.model_validate(job["spec"])
        worn = frame_for(body)
        # The garment the fit actually made — its cut frames, its ease. Anything
        # missing is rebuilt with the same careful sizing; never the bare tight cut.
        frames, ease, extra_ease, cut_note = walk_cut(spec, body, worn, job)
        built = assemble(spec, frames, worn, ease=ease, extra_ease=extra_ease)
        try:
            save_looks(cache, built, spec, body)  # the video wears these colours
        except Exception as e:
            print("EVENT " + json.dumps({
                "status": "PROGRESS", "stage": "walk_bake",
                "detail": f"could not save the garment colours: {e}"[:200]}), flush=True)
        check["cut"] = cut_note
        cloths, fabrics = built.cloths, built.fabrics
        seconds = float(job.get("seconds") or 60)
        # One wall-clock budget covers every try AND the agent's retries of this
        # stage (past time counts against it): the job must end predictably.
        budget = float(job.get("time_budget_s") or
                       (360 if seconds <= 15 else 540 if seconds <= 30 else 1200))
        # A short preview simulates at Blender's default quality (5) — about half the
        # cost of the full-length setting; the retry ladder raises it if it explodes.
        sim = {"cloth_substeps": job.get("cloth_substeps", 5 if seconds <= 30 else 10),
               "collision_margin": job.get("collision_margin", 0.003),
               "collision_quality": job.get("collision_quality", 2),
               "air": job.get("air", 2.0),
               "ramp_scale": job.get("ramp_scale", 1.0),
               "max_retries": job.get("max_retries", 2),
               "profile": profile or {},
               "breeze": float(job.get("breeze") or 0.0),
               "ease_boost_cm": float(job.get("ease_boost_cm") or 0.0)}
        prior = 0.0
        if report_path.exists():
            try:
                prev = json.loads(report_path.read_text())
                # Past time counts against the budget only when NOTHING about the job
                # changed — same cut, same sim. A repaired retry (more ease, different
                # cloth settings) is a new decision and gets a fair, fresh budget
                # (owner, 24 Dec: the retry must not be starved to one minute).
                same_cut = (float(prev.get("ease_boost_cm_used") or 0.0)
                            == float(job.get("ease_boost_cm") or 0.0))
                last_sim = ((prev.get("baked") or {}).get("attempts") or [{}])[-1].get("sim") or {}
                same_sim = all(last_sim.get(k) == sim.get(k) for k in
                               ("cloth_substeps", "collision_margin", "air")
                               if last_sim.get(k) is not None)
                if same_cut and same_sim:
                    prior = float(prev.get("baked", {}).get("stage_seconds", 0))
            except Exception:
                prior = 0.0
        t_stage = time.time()
        deadline = time.time() + max(20.0, budget - prior)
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
                                 "torn_early": bool(report.get("torn_early")),
                                 "exploded": blew, "seconds": report["seconds"]})
                if report["complete"] or report.get("timed_out") or report.get("torn_early"):
                    break
                # Cheapest stabilisers first (they cost no run time): a bigger
                # collision gap and thicker air, then a gentler ramp and better
                # collision solves, and only last more quality steps.
                sim = sim | {"cloth_substeps": min(40, round(sim["cloth_substeps"] * 1.25)),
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
                              "torn_early": bool(report.get("torn_early")),
                              "stopped_at": report.get("stopped_at", 0),
                              "attempts": attempts}
            # the cloth's own health: over-stretched cloth reads as tears in the video,
            # and a torn garment must never reach the render
            from fitme.garment.check import TOO_TORN, torn_pieces

            check["cloth"] = cloth_health(report["report"])
            check["ease_boost_cm_used"] = float(job.get("ease_boost_cm") or 0.0)
            torn = torn_pieces(report["report"])
            if torn:
                faults.append(TOO_TORN.format(pieces=", ".join(torn)))
            if not report["complete"]:
                last = attempts[-1]
                if last.get("torn_early"):
                    # the tear IS the story — told plainly by TOO_TORN above; note
                    # where it was caught instead of a misleading "did not finish"
                    check["torn_aborted_at"] = int(last.get("stopped_at") or 0) + 1
                elif last.get("timed_out"):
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
                              stage=stage if isinstance(stage, dict) else None,
                              spec=job.get("spec") if isinstance(job.get("spec"), dict) else None)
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
