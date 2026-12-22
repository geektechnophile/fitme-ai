# Paths: the repository's server/ folder (for fitme) and the lab data folder.
# Set FITME_LAB to point at a different lab folder (default ~/lab).
import os as _os, sys as _sys
from pathlib import Path as _Path
SERVER = str(_Path(__file__).resolve().parents[1])
LAB = _os.environ.get('FITME_LAB', str(_Path.home() / 'lab'))
"""Render finished outfits. shots.py OUT FILTER [views=0,180] [zoom=whole|z0,z1] [pixels] [samples]"""
import sys,time; sys.path.insert(0,SERVER); sys.path.insert(0,LAB)
import bpy
import numpy as np
from pathlib import Path
from mathutils import Vector
from t_finish import load,S
from fitme.garment.finish import finish
from fitme.blender.common import new_mesh,set_uv,load_image
from fitme.blender.dress import garment
from fitme.body.skin import *
import fitme.body.skin as skin
def scene(objs,views,z,tall,pixels,samples,out,cx=0.0,wide=None):
    s=bpy.context.scene
    w=bpy.data.worlds.new('w'); w.use_nodes=True; w.node_tree.nodes['Background'].inputs[0].default_value=(.80,.82,.85,1); w.node_tree.nodes['Background'].inputs[1].default_value=.45; s.world=w
    for tilt,turn,power in ((52,-38,2.6),(65,48,.7)):
        l=bpy.data.lights.new('l','SUN'); l.energy,l.angle=power,np.radians(25); o=bpy.data.objects.new('l',l); o.rotation_euler=(np.radians(tilt),0,np.radians(turn)); s.collection.objects.link(o)
    s.render.engine='CYCLES'; s.cycles.samples=samples; s.cycles.max_bounces=3; s.cycles.use_denoising=True; s.view_settings.view_transform='Standard'
    s.render.threads_mode='FIXED'; s.render.threads=2
    half=(wide or .40*tall)
    root=bpy.data.objects.new('root',None); s.collection.objects.link(root)
    for o in objs: o.parent=root
    cam=bpy.data.cameras.new('c'); cam.type='ORTHO'; c=bpy.data.objects.new('c',cam); s.collection.objects.link(c); s.camera=c
    h=z[1]-z[0]; cam.ortho_scale=max(2*half,h)
    s.render.resolution_y=pixels; s.render.resolution_x=int(round(pixels*2*half/h)); 
    from PIL import Image
    ims=[]
    for i,v in enumerate(views):
        root.rotation_euler=(0,0,np.radians(v)); c.location=(cx if v==0 else 0,-20,(z[0]+z[1])/2); c.rotation_euler=(np.pi/2,0,0)
        f=f'{LAB}/_v{i}.png'; s.render.filepath=f; bpy.ops.render.render(write_still=True); ims.append(Image.open(f).convert('RGB').copy())
    W=Image.new('RGB',(sum(i.width for i in ims),ims[0].height)); x=0
    for i in ims: W.paste(i,(x,0)); x+=i.width
    W.save(out)
def build(k,skin_colour=(0.42,0.24,0.16)):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    spec,b,c,v,r=load(k); o=finish(spec.ordered(),r['piece_of'],c,v,b)
    body=new_mesh('body',b.vertices,b.faces); m=bpy.data.materials.new('skin'); m.use_nodes=True; m.node_tree.nodes['Principled BSDF'].inputs['Base Color'].default_value=(*skin_colour,1); m.node_tree.nodes['Principled BSDF'].inputs['Roughness'].default_value=.6; body.data.materials.append(m)
    T=Path(LAB + '/tex')/k
    objs=[body]+[garment(f'p{i}',p,q,T) for i,(p,q) in enumerate(zip(o.pieces,o.points))]
    return b,o,objs
if __name__=='__main__':
    out=Path(sys.argv[1]); out.mkdir(parents=True,exist_ok=True); a=dict(x.split('=') for x in sys.argv[3:])
    views=[float(x) for x in a.get('views','0,180').split(',')]
    for f in sorted(S.glob('*.json')):
        k=f.stem
        if not any(x in k for x in sys.argv[2].split(',')): continue
        t=time.time(); b,o,objs=build(k); tall=b.stature
        z=(-.02*tall,1.03*tall) if a.get('z','')=='' else tuple(float(x)*tall for x in a['z'].split(','))
        scene(objs,views,z,tall,int(a.get('pixels',900)),int(a.get('samples',12)),str(out/f'{k}.png'),float(a.get('cx',0))*tall,float(a['wide'])*tall if 'wide' in a else None)
        print(k,round(time.time()-t,1),'s',flush=True)
