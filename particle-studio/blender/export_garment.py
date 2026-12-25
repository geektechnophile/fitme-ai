"""Import a garment in Blender and export a self-contained GLB.

Run with Blender 4.x:
  blender --background --python blender/export_garment.py -- input.abc output.glb [frame]
The input may also be .blend, .obj, .fbx, .glb or .gltf. This script exports
mesh objects only; animated inputs are evaluated at the requested frame.
"""
import os
import sys
import bpy

args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
if len(args) < 2:
    raise SystemExit('Usage: blender --background --python export_garment.py -- input output.glb [frame]')
source, target = map(os.path.abspath, args[:2])
frame = int(args[2]) if len(args) > 2 else 1
ext = os.path.splitext(source)[1].lower()
if not os.path.isfile(source):
    raise SystemExit(f'Input does not exist: {source}')
if not target.lower().endswith('.glb'):
    raise SystemExit('Output must end in .glb')

bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
if ext == '.blend':
    bpy.ops.wm.open_mainfile(filepath=source)
elif ext == '.abc':
    bpy.ops.wm.alembic_import(filepath=source)
elif ext == '.obj':
    bpy.ops.wm.obj_import(filepath=source)
elif ext == '.fbx':
    bpy.ops.import_scene.fbx(filepath=source)
elif ext in ('.glb', '.gltf'):
    bpy.ops.import_scene.gltf(filepath=source)
else:
    raise SystemExit(f'Unsupported input format: {ext}')

bpy.context.scene.frame_set(frame)
bpy.ops.object.select_all(action='DESELECT')
meshes = [obj for obj in bpy.context.scene.objects if obj.type == 'MESH']
if not meshes:
    raise SystemExit('No mesh objects found in input')
for obj in meshes:
    obj.select_set(True)
bpy.context.view_layer.objects.active = meshes[0]
os.makedirs(os.path.dirname(target), exist_ok=True)
bpy.ops.export_scene.gltf(filepath=target, export_format='GLB', use_selection=True,
                          export_apply=True, export_animations=False)
print(f'Exported {len(meshes)} mesh object(s) to {target} at frame {frame}')
