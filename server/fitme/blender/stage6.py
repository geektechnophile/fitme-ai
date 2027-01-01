"""Render orthographic stills, a static turntable and garment-only GLB from a fitted GLB.

Runs in an isolated child process; these are previews, not further cloth simulation.
"""
from __future__ import annotations
import math
import re
import sys
from pathlib import Path

import bpy  # isort: skip
from mathutils import Vector
from PIL import Image


def run(source: Path, out: Path):
    out.mkdir(parents=True, exist_ok=True)
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(source.resolve()))
    meshes = [o for o in bpy.context.scene.objects if o.type == 'MESH']
    garments = [o for o in meshes if re.fullmatch(r'piece\d+', o.name)]
    if not garments:
        raise ValueError('Fitted GLB contains no identifiable garment meshes')
    bpy.ops.object.select_all(action='DESELECT')
    for obj in garments: obj.select_set(True)
    bpy.context.view_layer.objects.active = garments[0]
    bpy.ops.export_scene.gltf(filepath=str((out/'drape.glb').resolve()), export_format='GLB',
                              use_selection=True, export_yup=True, export_animations=False)
    if not meshes:
        raise ValueError('Fitted GLB has no meshes')
    # 2D stills show the garment only, in black & white: hide every
    # non-garment mesh (the wearer's body) and frame on the garment.
    for obj in meshes:
        if obj not in garments:
            obj.hide_render = True
    corners = [obj.matrix_world @ Vector(corner) for obj in garments for corner in obj.bound_box]
    low = Vector(tuple(min(v[i] for v in corners) for i in range(3)))
    high = Vector(tuple(max(v[i] for v in corners) for i in range(3)))
    centre = (low + high) * .5
    size = high - low
    extent = max(size.x, size.y, size.z)
    if not math.isfinite(extent) or extent <= 0:
        raise ValueError('Invalid fitted bounds')
    scene=bpy.context.scene
    world=bpy.data.worlds.new('Neutral studio'); world.use_nodes=True
    world.node_tree.nodes['Background'].inputs[0].default_value=(0.8,0.8,0.8,1)
    world.node_tree.nodes['Background'].inputs[1].default_value=.8
    scene.world=world
    for location, energy in (((-3,-4,6),700),((4,-1,3),450),((0,4,5),350)):
        light=bpy.data.lights.new('Studio softbox','AREA'); light.energy=energy*extent*extent; light.shape='DISK'; light.size=4*extent
        obj=bpy.data.objects.new('Studio softbox',light); scene.collection.objects.link(obj)
        obj.location=centre+Vector(location)*extent
        obj.rotation_euler=(centre-obj.location).to_track_quat('-Z','Y').to_euler()
    camera=bpy.data.cameras.new('Orthographic camera'); camera.type='ORTHO'; camera.ortho_scale=extent*1.35
    cam=bpy.data.objects.new('Orthographic camera',camera); scene.collection.objects.link(cam); scene.camera=cam
    scene.render.engine='CYCLES'; scene.cycles.device='CPU'; scene.cycles.samples=8
    scene.cycles.use_denoising=True; scene.render.resolution_x=400; scene.render.resolution_y=520; scene.render.resolution_percentage=100
    scene.render.image_settings.file_format='PNG'; scene.render.film_transparent=False
    frames=[]
    for i in range(16):
        angle=2*math.pi*i/16
        cam.location=centre+Vector((math.sin(angle)*4*extent,-math.cos(angle)*4*extent,0))
        cam.rotation_euler=(centre-cam.location).to_track_quat('-Z','Y').to_euler()
        path=out/f'frame_{i:02d}.png'; scene.render.filepath=str(path.resolve())
        bpy.ops.render.render(write_still=True)
        with Image.open(path) as image: frames.append(image.convert('L').convert('RGB').copy())  # black & white 2D views
    frames[0].save(out/'front.png')
    frames[8].save(out/'back.png')
    frames[0].save(out/'turntable.gif',save_all=True,append_images=frames[1:],duration=120,loop=0,optimize=True)
    for i in range(16): (out/f'frame_{i:02d}.png').unlink()


if __name__ == '__main__':
    run(Path(sys.argv[1]),Path(sys.argv[2]))
