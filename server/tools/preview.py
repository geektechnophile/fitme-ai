"""Renders avatar files side by side, to look at them without opening a 3D program.

    python tools/preview.py avatars/anna/avatar.glb avatars/ravi/avatar.glb --out preview.png

It opens the finished .glb, so the picture shows what any other program would show. `--walk` also
moves the skeleton into a step, which needs the `body.npz` that sits next to the avatar.
"""

import argparse
import sys
from pathlib import Path

import bpy  # isort: skip  (must load first: it provides mathutils)
import numpy as np
from mathutils import Matrix, Vector

sys.path.insert(0, str(Path(__file__).parent.parent))

from fitme.blender.common import positions  # noqa: E402
from fitme.body.gait import Gait  # noqa: E402
from fitme.body.model import Body  # noqa: E402


def load(path: str) -> tuple[bpy.types.Object, bpy.types.Object]:
    """The skeleton and the skin in a .glb file."""
    before = set(bpy.data.objects)
    bpy.ops.import_scene.gltf(filepath=str(path))
    new = [o for o in bpy.data.objects if o not in before]
    rig = next(o for o in new if o.type == "ARMATURE")
    return rig, next(o for o in new if o.type == "MESH" and o.find_armature() == rig)


def pose(rig: bpy.types.Object, turns: dict[str, np.ndarray], root=(0, 0, 0)) -> None:
    """Apply a pose given as world-axis rotations, see fitme.body.pose."""
    for name, d in turns.items():
        b = rig.pose.bones[name]
        r = np.array(b.bone.matrix_local.to_3x3())
        b.rotation_mode = "QUATERNION"
        b.rotation_quaternion = Matrix((r.T @ d @ r).tolist()).to_quaternion()
    top = rig.pose.bones["root"]
    top.location = Vector(np.array(top.bone.matrix_local.to_3x3()).T @ np.asarray(root, float))
    bpy.context.view_layer.update()


def studio(width: float, low: float, high: float, pixels: int, samples: int) -> None:
    """Even light and a camera that sees 0..width across and low..high up, without perspective."""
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


def main() -> None:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("files", nargs="+")
    p.add_argument("--out", default="preview.png")
    p.add_argument("--views", default="0,45,180", help="degrees to turn each avatar (0 is front)")
    p.add_argument("--walk", action="store_true", help="add one more view, in mid-step")
    p.add_argument("--pixels", type=int, default=1600, help="picture width")
    p.add_argument("--samples", type=int, default=24, help="higher is smoother and slower")
    a = p.parse_args()

    bpy.ops.wm.read_factory_settings(use_empty=True)
    views = [(float(v), False) for v in a.views.split(",")] + ([(45.0, True)] if a.walk else [])
    width, floor = 0.0, 0.0
    for f in a.files:  # one row each, downwards
        rigs = [load(f) for _ in views]
        tall = float(np.ptp(positions(rigs[0][1])[:, 2]))
        floor -= tall * 1.08
        x = 0.0
        for (turn, walking), (rig, _) in zip(views, rigs, strict=True):
            half = (0.30 if walking else 0.36) * tall
            if walking:
                pose(rig, *Gait(Body.load(Path(f).with_name("body.npz"))).pose(0.28))
            rig.rotation_mode = "XYZ"
            rig.rotation_euler = (0, 0, np.radians(turn))
            rig.location = (x + half, 0, floor)
            x += 2 * half
        width = max(width, x)
    studio(width, floor - 0.04, 0.0, a.pixels, a.samples)
    s = bpy.context.scene
    s.render.filepath = str(Path(a.out).resolve())
    bpy.ops.render.render(write_still=True)
    print("wrote", s.render.filepath)


if __name__ == "__main__":
    main()
