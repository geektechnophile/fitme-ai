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
