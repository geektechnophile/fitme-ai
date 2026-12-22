"""Render the synthetic test captures for video intake: one shopper turning once.

The avatar stands facing the camera and rotates a full turn at constant speed over six
seconds — exactly the capture contract. Its own tape measurements are written beside the
video as ground truth, so the pipeline's accuracy table has a real answer to check
against (task 3.4). `--poor` degrades a capture instead (blurry, dark, head cut off)
for the re-capture guidance.

Usage:
    python tools/make_turn_video.py --sex female --height 162 --out ../lab/captures/female
    python tools/make_turn_video.py --sex male --height 178 --out ../lab/captures/male
    python tools/make_turn_video.py --poor --from ../lab/captures/female/turn.mp4 \
        --out ../lab/captures/poor
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

FRAMES = 32
FPS = 8.0


def render(argv: list[str]) -> int:
    try:
        import bpy  # noqa: F401
    except ImportError:
        if not os.environ.get("FITME_STUBS"):
            env = os.environ | {
                "FITME_STUBS": "1",
                "LD_LIBRARY_PATH": str(Path.home() / "stubs") + os.pathsep
                + os.environ.get("LD_LIBRARY_PATH", ""),
            }
            os.execve(sys.executable, [sys.executable, __file__, *argv[1:]], env)
        raise

    import numpy as np

    from fitme.body import solve
    from fitme.blender.common import new_mesh, reset
    from fitme.video import frames

    a = argparse.ArgumentParser(description=__doc__)
    a.add_argument("--sex", default="female", choices=["male", "female"])
    a.add_argument("--age", type=float, default=25)
    a.add_argument("--height", type=float, default=162, help="cm")
    a.add_argument("--bust", type=float, default=88)
    a.add_argument("--waist", type=float, default=72)
    a.add_argument("--hip", type=float, default=96)
    a.add_argument("--out", required=True)
    a.add_argument("--poor", action="store_true", help="degrade --from instead of rendering")
    a.add_argument("--from", dest="source", help="capture to degrade")
    args = a.parse_args(argv[1:])
    out = Path(args.out)
    out.mkdir(parents=True, exist_ok=True)

    if args.poor:
        return degrade(args.source, out)

    targets = {"stature": args.height / 100, "chest": args.bust / 100,
               "waist": args.waist / 100, "hip": args.hip / 100}
    body = solve.from_measurements(args.sex, args.age, targets, max_iter=40)
    tape = solve.measurer().measure(body.vertices, body.heads)
    (out / "tape_cm.json").write_text(json.dumps(
        {k: round(v * 100, 2) if k != "mass" else round(v, 2) for k, v in tape.items()},
        indent=1) + "\n")
    (out / "generating_targets.json").write_text(json.dumps(targets, indent=1) + "\n")

    scene = reset(8)
    # stand the body exactly on the rotation axis: a turn in place, not an orbit
    verts = body.vertices.copy()
    verts[:, 0] -= 0.5 * (verts[:, 0].max() + verts[:, 0].min())
    verts[:, 1] -= 0.5 * (verts[:, 1].max() + verts[:, 1].min())
    verts[:, 2] -= verts[:, 2].min()
    height = float(verts[:, 2].max())
    world = bpy.data.worlds.new("studio")
    world.use_nodes = True
    world.node_tree.nodes["Background"].inputs[0].default_value = (0.78, 0.79, 0.81, 1)
    world.node_tree.nodes["Background"].inputs[1].default_value = 1.0
    scene.world = world
    bpy.ops.mesh.primitive_plane_add(size=20, location=(0, 0, 0))
    floor = bpy.context.object
    floor.name = "floor"
    shade(floor, (0.76, 0.77, 0.79), 0.9)

    person = new_mesh("person", verts, body.faces)
    shade(person, (0.16, 0.13, 0.11), 0.8)  # clearly darker than the wall behind

    light = bpy.data.lights.new("sun", "SUN")
    light.energy = 1.0
    lamp = bpy.data.objects.new("sun", light)
    lamp.rotation_euler = (0.9, 0, 0.6)
    scene.collection.objects.link(lamp)

    cam_data = bpy.data.cameras.new("camera")
    cam_data.type = "ORTHO"
    cam_data.ortho_scale = 1.5 * height  # head and feet comfortably inside the frame
    cam = bpy.data.objects.new("camera", cam_data)
    cam.location = (0, -6, 0.5 * height)
    cam.rotation_euler = (np.pi / 2, 0, 0)
    scene.collection.objects.link(cam)
    scene.camera = cam
    scene.render.resolution_x, scene.render.resolution_y = 640, 480
    scene.render.engine = "CYCLES"
    scene.cycles.samples = 3
    scene.cycles.device = "CPU"

    paths = []
    work = out / "frames"
    work.mkdir(exist_ok=True)
    for i in range(FRAMES):
        person.rotation_euler = (0, 0, 2 * np.pi * i / FRAMES)  # one constant-speed turn
        scene.render.filepath = str(work / f"f_{i:04d}.png")
        bpy.ops.render.render(write_still=True)
        paths.append(Path(scene.render.filepath))
        if i % 8 == 0:
            print(f"    frame {i}/{FRAMES}", flush=True)
    frames.encode(paths, FPS, out / "turn.mp4")
    print(f"capture: {out / 'turn.mp4'} ({FRAMES} frames at {FPS} fps)")
    return 0


def degrade(source: str | None, out: Path) -> int:
    """A capture the QC must reject: blurry, dark, and the head cut off."""
    from PIL import Image, ImageEnhance, ImageFilter

    from fitme.video import frames

    if not source:
        raise SystemExit("--poor needs --from <capture.mp4>")
    paths = frames.decode(source, out / "frames", fps=FPS)
    bad = []
    for p in paths:
        im = Image.open(p).convert("RGB")
        w, h = im.size
        im = im.crop((0, int(0.22 * h), w, h)).resize((w, h))  # head out of frame
        im = im.filter(ImageFilter.GaussianBlur(9))  # blurry
        im = ImageEnhance.Brightness(im).enhance(0.18)  # dark
        path = out / f"{p.stem}_bad.png"
        im.save(path)
        bad.append(path)
    frames.encode(bad, FPS, out / "turn.mp4")
    print(f"poor capture: {out / 'turn.mp4'}")
    return 0


def shade(o, colour, roughness):
    import bpy

    m = bpy.data.materials.new(o.name)
    m.use_nodes = True
    shader = m.node_tree.nodes["Principled BSDF"]
    shader.inputs["Base Color"].default_value = (*colour, 1)
    shader.inputs["Roughness"].default_value = roughness
    o.data.materials.append(m)


if __name__ == "__main__":
    sys.exit(render(sys.argv))
