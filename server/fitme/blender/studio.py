"""Light, camera and mannequins for pictures of people and garments."""

from __future__ import annotations

from pathlib import Path

import bpy  # isort: skip  (must load first: it provides mathutils)
import numpy as np

from fitme.blender.common import load_image, new_mesh, set_uv
from fitme.body import skin
from fitme.body.model import Body


def material(colour: str, surface: str) -> bpy.types.Material:
    """Skin, suit and eyes from the two pictures `fitme.body.skin.textures` paints."""
    m = bpy.data.materials.new("avatar")
    m.use_nodes = True
    nodes, links = m.node_tree.nodes, m.node_tree.links
    shader = nodes["Principled BSDF"]
    base = nodes.new("ShaderNodeTexImage")
    base.image = load_image(colour)
    links.new(base.outputs["Color"], shader.inputs["Base Color"])
    rough = nodes.new("ShaderNodeTexImage")
    rough.image = load_image(surface, data=True)
    split = nodes.new("ShaderNodeSeparateColor")
    links.new(rough.outputs["Color"], split.inputs["Color"])
    links.new(split.outputs["Green"], shader.inputs["Roughness"])
    links.new(split.outputs["Blue"], shader.inputs["Metallic"])
    return m


def mannequin(body: Body, folder: Path, shown: np.ndarray, **suit) -> bpy.types.Object:
    """The faces of the body in `shown` as an object. `suit` says which halves of the plain suit it wears."""
    colour, surface = skin.textures(**suit)
    colour.save(folder / "skin.png")
    surface.save(folder / "skin_surface.png")
    o = new_mesh("body", body.vertices, body.faces[shown])
    set_uv(o, body.uv[shown])
    o.data.materials.append(material(str(folder / "skin.png"), str(folder / "skin_surface.png")))
    return o


def studio(width: float, low: float, high: float, pixels: int, samples: int) -> None:
    """Even light and a camera that sees 0..width across and low..high up, without perspective.

    `pixels` is the width of the picture. It is rendered on the processor.
    """
    s = bpy.context.scene
    world = bpy.data.worlds.new("studio")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.80, 0.82, 0.85, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.55
    s.world = world
    for tilt, turn, power in ((52, -38, 2.4), (65, 48, 0.8)):
        light = bpy.data.lights.new("soft", "SUN")
        light.energy, light.angle = power, np.radians(35)
        o = bpy.data.objects.new("soft", light)
        o.rotation_euler = (np.radians(tilt), 0, np.radians(turn))
        s.collection.objects.link(o)
    height = high - low
    cam = bpy.data.cameras.new("camera")
    cam.type, cam.ortho_scale = "ORTHO", max(width, height)
    o = bpy.data.objects.new("camera", cam)
    o.location, o.rotation_euler = (width / 2, -20, (low + high) / 2), (np.pi / 2, 0, 0)
    s.collection.objects.link(o)
    s.camera = o
    s.render.engine = "CYCLES"
    s.cycles.samples, s.cycles.max_bounces, s.cycles.use_denoising = samples, 3, True
    s.render.resolution_x, s.render.resolution_y = pixels, round(pixels * height / width)
    s.view_settings.view_transform = "Standard"


def shoot(path: Path) -> None:
    """Render to a .png, or to a .jpg that is small enough for a gallery."""
    r = bpy.context.scene.render
    r.image_settings.file_format = "JPEG" if path.suffix in (".jpg", ".jpeg") else "PNG"
    r.image_settings.quality = 88
    r.filepath = str(path.resolve())
    bpy.ops.render.render(write_still=True)


# ---------------------------------------------------------------- the canonical studio scene

SCENE_TEMPLATE = "studio_ramp_1m 1.0"  # metres, neutral ramp, three-point light


def backdrop(k: float) -> bpy.types.Object:
    """Neutral grey cyclorama: a floor that curves up into a wall behind the subject."""
    ys = np.concatenate([np.linspace(-1.2 * k, 0.55 * k, 8),
                         0.55 * k + 0.45 * k * np.sin(np.linspace(0, np.pi / 2, 6))[1:],
                         np.linspace(1.0 * k, 1.0 * k, 4)[1:]])
    zs = np.concatenate([np.zeros(8),
                         0.45 * k * (1 - np.cos(np.linspace(0, np.pi / 2, 6)))[1:],
                         np.linspace(0.45 * k, 1.6 * k, 4)[1:]])
    x = np.array([-1.6 * k, 1.6 * k])
    v = np.array([[xi, y, z] for y, z in zip(ys, zs, strict=True) for xi in x])
    faces = np.array([[2 * i, 2 * i + 1, 2 * i + 3, 2 * i + 2] for i in range(len(ys) - 1)])
    o = new_mesh("backdrop", v, faces)
    m = bpy.data.materials.new("backdrop")
    m.use_nodes = True
    shader = m.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (0.42, 0.43, 0.45, 1)
    shader.inputs["Roughness"].default_value = 0.9
    o.data.materials.append(m)
    return o


def three_point() -> None:
    """Key, fill and rim lights: the same directions whatever the subject or its size."""
    for tilt, turn, power, spread in ((52, -38, 3.0, 25), (65, 48, 1.1, 40), (-58, 160, 1.8, 20)):
        light = bpy.data.lights.new("key" if power > 2 else "fill" if turn > 0 else "rim", "SUN")
        light.energy, light.angle = power, np.radians(spread)
        o = bpy.data.objects.new(light.name, light)
        o.rotation_euler = (np.radians(tilt), 0, np.radians(turn))
        bpy.context.scene.collection.objects.link(o)


def scene(stature: float, width: int, height: int, samples: int) -> str:
    """The canonical studio: metres, ramp backdrop, three-point light, camera on the body.

    The engine is the caller's choice — this only sets the world up. Returns the scene template
    name for telemetry.
    """
    s = bpy.context.scene
    s.unit_settings.system, s.unit_settings.scale_length = "METRIC", 1.0
    world = bpy.data.worlds.new("studio")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.42, 0.43, 0.45, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 0.6
    s.world = world
    backdrop(stature)
    three_point()
    cam = bpy.data.cameras.new("camera")
    cam.type = "ORTHO"
    cam.ortho_scale = max(1.20 * stature, 1.12 * stature * width / height)
    o = bpy.data.objects.new("camera", cam)
    o.location, o.rotation_euler = (0, -20, 0.55 * stature), (np.pi / 2, 0, 0)
    s.collection.objects.link(o)
    s.camera = o
    s.render.resolution_x, s.render.resolution_y = width, height
    s.render.resolution_percentage = 100
    s.cycles.samples, s.cycles.max_bounces, s.cycles.use_denoising = samples, 3, True
    s.view_settings.view_transform = "Standard"
    return SCENE_TEMPLATE
