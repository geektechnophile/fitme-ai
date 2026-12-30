"""Construct an editable emperor-penguin chick and rig in Blender 4.x.

Usage: blender --background --python blender/create_penguin.py -- penguin.blend [penguin.glb]
The optional GLB exports a static, skinned mesh with its armature; Blender remains
canonical for IK controls and the example waddle action.
"""
import math
import os
import sys
import bpy
from mathutils import Vector

args = sys.argv[sys.argv.index('--') + 1:] if '--' in sys.argv else []
if not args:
    raise SystemExit('Usage: blender --background --python create_penguin.py -- penguin.blend [penguin.glb]')
blend_path = os.path.abspath(args[0])
glb_path = os.path.abspath(args[1]) if len(args) > 1 else None
if not blend_path.lower().endswith('.blend') or (glb_path and not glb_path.lower().endswith('.glb')):
    raise SystemExit('Output paths must end in .blend and .glb respectively')

bpy.ops.object.select_all(action='SELECT')
bpy.ops.object.delete(use_global=False)
scene = bpy.context.scene
scene.unit_settings.system = 'METRIC'
scene.unit_settings.length_unit = 'CENTIMETERS'
scene.render.fps = 24
scene.frame_start, scene.frame_end = 1, 48


def material(name, color, roughness=.55):
    mat = bpy.data.materials.new(name)
    mat.diffuse_color = (*color, 1)
    mat.use_nodes = True
    shader = mat.node_tree.nodes.get('Principled BSDF')
    shader.inputs['Base Color'].default_value = (*color, 1)
    shader.inputs['Roughness'].default_value = roughness
    return mat

gray = material('Down · soft gray', (.37, .39, .41), .9)
black = material('Crown · charcoal', (.025, .03, .035), .85)
white = material('Cheeks · warm white', (.83, .84, .82), .92)
keratin = material('Beak and feet · charcoal', (.025, .027, .03), .5)
eye_mat = material('Eyes · black', (.005, .006, .007), .25)


def ellipsoid(name, location, scale, mat, rotation_y=0):
    bpy.ops.mesh.primitive_uv_sphere_add(segments=32, ring_count=20, location=location)
    obj = bpy.context.object
    obj.name = name
    obj.scale = scale
    obj.rotation_euler[1] = rotation_y
    bpy.ops.object.transform_apply(location=False, rotation=False, scale=True)
    obj.data.materials.append(mat)
    for polygon in obj.data.polygons:
        polygon.use_smooth = True
    return obj

def ring_mesh(name, rings, mat, segments=32):
    """Build a smooth, mostly-quad mesh from (center x,y,z, radius x,y) rings."""
    vertices, faces = [], []
    for cx, cy, z, rx, ry in rings:
        for i in range(segments):
            angle=2*math.pi*i/segments
            vertices.append((cx+rx*math.cos(angle), cy+ry*math.sin(angle), z))
    for row in range(len(rings)-1):
        for i in range(segments):
            j=(i+1)%segments
            faces.append((row*segments+i,row*segments+j,(row+1)*segments+j,(row+1)*segments+i))
    # Close the ends; intermediate surface consists of quads.
    faces.append(tuple(reversed(range(segments))))
    faces.append(tuple((len(rings)-1)*segments+i for i in range(segments)))
    mesh=bpy.data.meshes.new(name+' · mesh'); mesh.from_pydata(vertices, [], faces); mesh.update()
    obj=bpy.data.objects.new(name, mesh); bpy.context.collection.objects.link(obj)
    obj.data.materials.append(mat)
    for polygon in mesh.polygons: polygon.use_smooth=True
    return obj

# Z is up; the face points toward -Y. Dimensions are in metres. Profiles are
# inferred from the turnaround sheets, not measured original mesh topology.
# Torso: approximately 45 cm high, 26 cm wide and 26 cm deep, fuller below.
body=ring_mesh('Chick · sculpted torso', [
    (0,.004,.035,.045,.045), (0,.004,.045,.078,.073),
    (0,.004,.065,.101,.097), (0,.003,.095,.118,.115),
    (0,.002,.13,.127,.126), (0,.001,.18,.130,.130),
    (0,0,.23,.128,.129), (0,0,.28,.121,.125),
    (0,.002,.33,.109,.113), (0,.003,.38,.094,.097),
    (0,.004,.42,.081,.083), (0,.004,.455,.072,.073),
    (0,.004,.485,.060,.061)
], gray, 48)
head = ellipsoid('Chick · crown', (0, 0, .516), (.084, .079, .084), black)
cheeks = [ellipsoid('Cheek.L', (.036, -.065, .511), (.037, .018, .048), white),
          ellipsoid('Cheek.R', (-.036, -.065, .511), (.037, .018, .048), white)]
# Curved, tapered flippers, ~18 cm long and ~6 cm across their widest side.
flippers=[]
for sign, side in [(1,'L'),(-1,'R')]:
    profile=[(.191,.0,.224,.005,.006),(.187,.0,.234,.010,.013),
             (.179,.0,.254,.015,.022),(.168,.0,.278,.019,.029),
             (.155,.0,.305,.021,.030),(.142,.0,.333,.021,.028),
             (.129,.0,.360,.019,.025),(.119,.0,.385,.016,.022),
             (.113,.0,.406,.013,.017)]
    flippers.append(ring_mesh('Flipper.'+side, [(sign*x,y,z,rx,ry) for x,y,z,rx,ry in profile], gray, 24))
# Legs sit partly inside the torso; the 14 cm leg height includes the hidden
# upper portion. Three individual toes and claws make the foot silhouette legible.
feet=[]; legs=[]; toes=[]
for sign,side in [(1,'L'),(-1,'R')]:
    x=sign*.052
    legs.append(ring_mesh('Leg.'+side, [
        (x,.002,.025,.018,.022),(x,.001,.04,.020,.023),
        (x,.008,.065,.017,.020),(x,.008,.09,.018,.020),
        (x,.002,.12,.025,.025),(x,0,.155,.034,.031)],keratin,24))
    feet.append(ellipsoid('Foot.'+side, (x,-.028,.021), (.035,.052,.018),keratin))
    for n in range(3):
        toes.append((ellipsoid('Toe.'+side+'.'+str(n+1), (x+(n-1)*.022,-.065,.014), (.012,.033,.012),keratin),side))
tail=ellipsoid('Chick · tail', (0,.116,.07), (.045,.043,.028),gray)
rigid = []
for sign, side in [(1, 'L'), (-1, 'R')]:
    rigid.append((ellipsoid('Eye.' + side, (sign*.037, -.083, .522), (.010, .008, .011), eye_mat), 'Head'))
    for n in range(3):
        rigid.append((ellipsoid('Claw.' + side + '.' + str(n+1), (sign*.052+(n-1)*.022, -.096, .013), (.007, .011, .006), keratin), 'Toes.' + side))
rigid.append((ellipsoid('Beak_Upper', (0, -.099, .486), (.027, .035, .013), keratin), 'Beak_Upper'))
rigid.append((ellipsoid('Beak_Lower', (0, -.098, .477), (.024, .029, .008), keratin), 'Beak_Lower'))

# The disconnected smooth surfaces remain easy to edit; this is not a production
# retopologized single quad skin and should be remeshed/retopologized in Blender.
bpy.ops.object.armature_add(enter_editmode=True, location=(0, 0, 0))
rig = bpy.context.object
rig.name = 'EP-Chick · Rig'
arm = rig.data
arm.name = 'EP-Chick · Armature'
arm.edit_bones.remove(arm.edit_bones[0])


def bone(name, head, tail, parent=None, deform=True):
    b = arm.edit_bones.new(name)
    b.head, b.tail = head, tail
    b.use_deform = deform
    if parent:
        b.parent = arm.edit_bones[parent]
    return b

bone('Root', (0, 0, 0), (0, 0, .06), deform=False)
bone('Pelvis', (0, 0, .12), (0, 0, .22), 'Root')
bone('Spine_01', (0, 0, .22), (0, 0, .30), 'Pelvis')
bone('Spine_02', (0, 0, .30), (0, 0, .38), 'Spine_01')
bone('Chest', (0, 0, .38), (0, 0, .43), 'Spine_02')
bone('Neck', (0, 0, .43), (0, 0, .47), 'Chest')
bone('Head', (0, 0, .47), (0, 0, .57), 'Neck')
bone('Beak_Upper', (0, -.05, .49), (0, -.12, .49), 'Head')
bone('Beak_Lower', (0, -.05, .48), (0, -.12, .48), 'Head')
bone('Tail', (0, .08, .12), (0, .15, .10), 'Pelvis')
for sign, side in [(1, 'L'), (-1, 'R')]:
    def co(x, y, z): return (sign*x, y, z)
    bone('Clavicle.'+side, co(.02, 0, .42), co(.10, 0, .40), 'Chest')
    bone('Flipper_Upper.'+side, co(.10, 0, .40), co(.15, 0, .32), 'Clavicle.'+side)
    bone('Flipper_Lower.'+side, co(.15, 0, .32), co(.18, 0, .24), 'Flipper_Upper.'+side)
    bone('Flipper_Tip.'+side, co(.18, 0, .24), co(.20, 0, .20), 'Flipper_Lower.'+side)
    bone('Thigh.'+side, co(.05, 0, .18), co(.05, -.015, .10), 'Pelvis')
    bone('Shin.'+side, co(.05, -.015, .10), co(.05, 0, .035), 'Thigh.'+side)
    bone('Foot.'+side, co(.05, 0, .035), co(.05, -.07, .035), 'Shin.'+side)
    bone('Toes.'+side, co(.05, -.07, .035), co(.05, -.10, .035), 'Foot.'+side)
    bone('Foot_IK.'+side, co(.05, 0, .035), co(.05, -.055, .035), 'Root', False)
    bone('Knee_Pole.'+side, co(.05, -.18, .10), co(.05, -.18, .14), 'Root', False)
    bone('Flipper_IK.'+side, co(.20, 0, .20), co(.23, 0, .20), 'Root', False)
bpy.ops.object.mode_set(mode='POSE')
for side in ('L', 'R'):
    ik = rig.pose.bones['Shin.'+side].constraints.new('IK')
    ik.target = rig; ik.subtarget = 'Foot_IK.'+side
    ik.pole_target = rig; ik.pole_subtarget = 'Knee_Pole.'+side
    ik.chain_count = 2
    # Muted by default: animate flipper bones directly for FK, or enable this IK.
    fik = rig.pose.bones['Flipper_Lower.'+side].constraints.new('IK')
    fik.target = rig; fik.subtarget = 'Flipper_IK.'+side; fik.chain_count = 2; fik.mute = True
for pb in rig.pose.bones:
    if pb.name.endswith('.L'): pb.color.palette = 'THEME04'
    elif pb.name.endswith('.R'): pb.color.palette = 'THEME03'
    else: pb.color.palette = 'THEME09'
bpy.ops.object.mode_set(mode='OBJECT')
rig.show_in_front = True

# Smooth deterministic region weights, editable in Weight Paint mode. These are
# initial weights, not Blender automatic weights or final production cleanup.
def bind_region(obj, influences):
    obj.parent = rig
    mod = obj.modifiers.new('Armature', 'ARMATURE'); mod.object = rig
    groups = {name: obj.vertex_groups.new(name=name) for name in influences}
    for vert in obj.data.vertices:
        world = obj.matrix_world @ vert.co
        raw = []
        for name in influences:
            b = rig.data.bones[name]
            a, end = b.head_local, b.tail_local
            ab = end - a
            t = max(0., min(1., (world-a).dot(ab)/max(ab.length_squared, 1e-8)))
            distance = (world-(a+ab*t)).length
            raw.append(1. / max(distance, .02)**3)
        total = sum(raw)
        for name, weight in zip(influences, raw):
            if weight / total > .001: groups[name].add([vert.index], weight/total, 'REPLACE')

bind_region(body, ['Pelvis','Spine_01','Spine_02','Chest'])
bind_region(head, ['Neck','Head'])
for obj in cheeks: bind_region(obj, ['Head'])
for obj, side in zip(flippers, ('L','R')):
    bind_region(obj, ['Clavicle.'+side, 'Flipper_Upper.'+side, 'Flipper_Lower.'+side, 'Flipper_Tip.'+side])
for obj, side in zip(feet, ('L','R')): bind_region(obj, ['Foot.'+side, 'Toes.'+side])
for obj, side in zip(legs, ('L','R')): bind_region(obj, ['Thigh.'+side, 'Shin.'+side, 'Foot.'+side])
for obj, side in toes: bind_region(obj, ['Toes.'+side])
bind_region(tail, ['Pelvis', 'Tail'])
for obj, name in rigid: bind_region(obj, [name])

# In-place preview waddle: approximately 12-degree lean, alternating foot IK.
# It is a starting action rather than a validated 20 cm planted-foot walk cycle.
for frame, lean, left, right in [(1,0,0,0),(13,12,.10,-.10),(25,0,0,0),(37,-12,-.10,.10),(49,0,0,0)]:
    pb=rig.pose.bones['Pelvis']; pb.rotation_mode='XYZ'; pb.rotation_euler[1]=math.radians(lean); pb.keyframe_insert('rotation_euler',frame=frame)
    for side, stride in [('L',left),('R',right)]:
        ctrl=rig.pose.bones['Foot_IK.'+side]; ctrl.location.y=stride; ctrl.location.z=max(0.,stride)*.25; ctrl.keyframe_insert('location',frame=frame)
        wing=rig.pose.bones['Flipper_Upper.'+side]; wing.rotation_mode='XYZ'; wing.rotation_euler[1]=math.radians((-1 if side=='L' else 1)*lean); wing.keyframe_insert('rotation_euler',frame=frame)
if rig.animation_data and rig.animation_data.action:
    rig.animation_data.action.name='Chick · preview waddle'
scene.frame_set(1)
bpy.ops.object.select_all(action='DESELECT'); rig.select_set(True); bpy.context.view_layer.objects.active=rig
os.makedirs(os.path.dirname(blend_path), exist_ok=True)
bpy.ops.wm.save_as_mainfile(filepath=blend_path)
if glb_path:
    os.makedirs(os.path.dirname(glb_path), exist_ok=True)
    bpy.ops.export_scene.gltf(filepath=glb_path, export_format='GLB', export_animations=True)
print('Created', blend_path, 'and', glb_path if glb_path else 'no GLB')
